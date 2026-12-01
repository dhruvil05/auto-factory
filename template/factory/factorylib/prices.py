"""Model prices: public price lists to fill Settings → Prices, and time-of-day prices.

Two public lists, read only when you press Find or Refresh in the dashboard and then
kept for a day in factory/jobs/_prices/ (nothing about you or your project is sent):
- OpenRouter's model list: its own prices, including hours when a model costs more.
- LiteLLM's price file: list prices of many providers (DeepSeek, OpenAI, Anthropic,
  Google, Mistral, Azure, Bedrock, …).

A price (config.json `prices_usd_per_mtok.<model>`) is USD per million tokens:
{"input", "output", "cache_read"?, "cache_write_5m"?, "cache_write_1h"?,
 "source"?: "openrouter:<id>" | "litellm:<id>", "updated"?: "YYYY-MM-DD",
 "schedule"?: [{"days": ["mon", …], "from": "01:00", "to": "04:00", "input"?, "output"?, "cache_read"?}]}
Schedule times are UTC; `to` may be "24:00"; a window may wrap past midnight.

LiteLLM lists one price per model. For providers in KNOWN_HOURS that is the peak
price, and their own price page has cheaper hours: those entries get the hours added.
"""

import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from . import jobs, paths
from .files import atomic_write

LISTS = {
    "openrouter": "https://openrouter.ai/api/v1/models",
    "litellm": "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json",
}
CACHE = paths.JOBS / "_prices"
MAX_AGE = 24 * 3600
MAX_BYTES = 30 * 1024 * 1024
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
PRICE_KEYS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$|^24:00$")
WEEKDAYS = DAYS[:5]

# Time-of-day prices the public lists leave out, by LiteLLM provider. LiteLLM's price is
# the peak price; off-peak is `offpeak` times it. Check the page when the provider changes prices.
KNOWN_HOURS = {
    "deepseek": {
        "page": "https://api-docs.deepseek.com/quick_start/pricing",
        "checked": "2026-12-01",
        "offpeak": 0.5,
        "peak": [{"days": WEEKDAYS, "from": "01:00", "to": "04:00"},
                 {"days": WEEKDAYS, "from": "06:00", "to": "10:00"}],
    },
}


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f >= 0 else None


def per_million(per_token):
    v = _num(per_token)
    return None if v is None else float(f"{v * 1e6:.6g}")


# ---- reading the lists ----------------------------------------------------------

def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "auto-factory", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("the price list is unexpectedly large")
    return json.loads(data)


def _hhmm(v, end=False):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return "24:00" if end else "00:00"
    if end and v == 0:
        return "24:00"
    return f"{v // 100:02d}:{v % 100:02d}"


def from_openrouter(data):
    out = []
    for m in (data or {}).get("data") or []:
        pr = m.get("pricing") or {}
        base = {"input": per_million(pr.get("prompt")), "output": per_million(pr.get("completion"))}
        if not m.get("id") or base["input"] is None or base["output"] is None:
            continue
        if pr.get("input_cache_read") not in (None, ""):
            base["cache_read"] = per_million(pr.get("input_cache_read"))
        if pr.get("input_cache_write") not in (None, ""):
            base["cache_write_5m"] = per_million(pr.get("input_cache_write"))
        schedule = []
        for o in pr.get("overrides") or []:
            alt = {"input": per_million(o.get("prompt")), "output": per_million(o.get("completion")),
                   "cache_read": per_million(o.get("input_cache_read"))}
            alt = {k: v for k, v in alt.items() if v is not None}
            if all(base.get(k) == v for k, v in alt.items()):
                continue  # the same as the base price: no need to keep it
            days = [d[:3].lower() for d in o.get("utc_days") or DAYS if d[:3].lower() in DAYS]
            schedule.append({"days": days or list(DAYS), "from": _hhmm(o.get("utc_start", 0)),
                             "to": _hhmm(o.get("utc_end", 0), end=True), **alt})
        out.append({"source": f"openrouter:{m['id']}", "list": "openrouter", "id": m["id"],
                    "name": m.get("name") or m["id"], "provider": "OpenRouter", **base,
                    **({"schedule": schedule} if schedule else {})})
    return out


def from_litellm(data):
    out = []
    for key, v in (data or {}).items():
        if not isinstance(v, dict) or v.get("mode") not in (None, "chat", "responses", "completion"):
            continue
        inp, outp = per_million(v.get("input_cost_per_token")), per_million(v.get("output_cost_per_token"))
        if inp is None or outp is None:
            continue
        e = {"source": f"litellm:{key}", "list": "litellm", "id": key, "name": key,
             "provider": str(v.get("litellm_provider") or ""), "input": inp, "output": outp}
        if v.get("cache_read_input_token_cost") is not None:
            e["cache_read"] = per_million(v.get("cache_read_input_token_cost"))
        if v.get("cache_creation_input_token_cost") is not None:
            e["cache_write_5m"] = per_million(v.get("cache_creation_input_token_cost"))
        out.append(e)
    return out


PARSE = {"openrouter": from_openrouter, "litellm": from_litellm}


def with_known_hours(entry):
    """A LiteLLM entry with its provider's cheaper hours, when the list leaves them out."""
    known = KNOWN_HOURS.get(entry.get("provider")) if entry.get("list") == "litellm" else None
    if not known or entry.get("schedule"):
        return entry
    listed = {k: entry[k] for k in PRICE_KEYS if entry.get(k) is not None}
    off = {k: float(f"{v * known['offpeak']:.6g}") for k, v in listed.items()}
    return {**entry, **off, "schedule": [{**w, "days": list(w["days"]), **listed} for w in known["peak"]],
            "hours_from": known["page"], "hours_checked": known["checked"]}


def load_list(name, refresh=False):
    """(entries, fetched_at, error). A fresh copy on disk is used; else it is downloaded.
    When the download fails, an old copy (if any) is used and the error is reported."""
    file = CACHE / f"{name}.json"
    cached = None
    try:
        cached = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if cached and not refresh and time.time() - cached.get("ts", 0) < MAX_AGE:
        return [with_known_hours(e) for e in cached["entries"]], cached.get("fetched"), None
    try:
        entries = PARSE[name](_fetch(LISTS[name]))
    except (urllib.error.URLError, OSError, ValueError) as e:
        why = str(getattr(e, "reason", e))[:200]
        old = (cached or {}).get("entries", [])
        return [with_known_hours(x) for x in old], (cached or {}).get("fetched"), f"{name}: {why}"
    CACHE.mkdir(parents=True, exist_ok=True)
    atomic_write(file, json.dumps({"ts": time.time(), "fetched": jobs.now(), "entries": entries}))
    return [with_known_hours(e) for e in entries], jobs.now(), None


def catalog(refresh=False):
    entries, info, errors = [], {}, []
    for name in LISTS:
        got, fetched, err = load_list(name, refresh)
        entries += got
        info[name] = fetched
        if err:
            errors.append(err)
    return entries, info, errors


# ---- searching ----------------------------------------------------------------

def _words(s):
    return [w for w in re.split(r"[^a-z0-9]+", str(s).lower()) if w]


def score(query, entry):
    """Higher is a better match; 0 = no match. Every query word must appear in the id."""
    q = _words(query)
    if not q:
        return 0
    idw = _words(entry["id"])
    text = " ".join(idw)
    if not all(any(w == x or x.startswith(w) for x in idw) or w in text for w in q):
        return 0
    s = 100.0
    tail = entry["id"].lower().rsplit("/", 1)[-1]
    if tail == str(query).lower() or entry["id"].lower() == str(query).lower():
        s += 100
    if q[0] in (entry.get("provider") or "").lower() or entry["id"].lower().startswith(q[0]):
        s += 20  # the maker's own listing first (deepseek/… for "deepseek-…")
    if entry["list"] == "openrouter":
        s += 5
    s -= 3 * (len(idw) - len(q))  # fewer extra words = closer
    return s


def search(query, limit=20, refresh=False):
    entries, info, errors = catalog(refresh)
    ranked = sorted(((score(query, e), e) for e in entries), key=lambda x: (-x[0], x[1]["id"]))
    return [e for s, e in ranked if s > 0][:limit], info, errors


def lookup(source, refresh=False):
    """The list entry a saved price came from, or None."""
    name = (source or "").split(":", 1)[0]
    if name not in LISTS:
        return None
    entries, _, _ = load_list(name, refresh)
    return next((e for e in entries if e["source"] == source), None)


def as_price(entry):
    """A list entry as a config.json price."""
    p = {k: entry[k] for k in PRICE_KEYS if entry.get(k) is not None}
    p["source"] = entry["source"]
    p["updated"] = jobs.now()[:10]
    if entry.get("schedule"):
        p["schedule"] = entry["schedule"]
    return p


# ---- prices by time -----------------------------------------------------------

def parse_time(iso):
    if isinstance(iso, datetime):
        return iso
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def price_at(p, when):
    """The price in force at `when` (UTC): the first schedule window that holds it, else the base."""
    t = parse_time(when)
    if not t or not p.get("schedule"):
        return p
    day, hm = DAYS[t.weekday()], t.strftime("%H:%M")
    for w in p["schedule"]:
        if day not in w.get("days", DAYS):
            continue
        a, b = w.get("from", "00:00"), w.get("to", "24:00")
        inside = (a <= hm < b) if a <= b else (hm >= a or hm < b)
        if inside:
            return {**p, **{k: w[k] for k in PRICE_KEYS if k in w}}
    return p


def check_schedule(where, schedule):
    """Problems with a price's schedule, as messages."""
    if not isinstance(schedule, list):
        return [f"{where}.schedule must be a list"]
    e = []
    for i, w in enumerate(schedule):
        if not isinstance(w, dict):
            e.append(f"{where}.schedule[{i}] must be an object")
            continue
        days = w.get("days", DAYS)
        if not isinstance(days, list) or any(d not in DAYS for d in days):
            e.append(f"{where}.schedule[{i}].days must list days from: {', '.join(DAYS)}")
        for k in ("from", "to"):
            if not isinstance(w.get(k, "00:00"), str) or not TIME.match(w.get(k, "00:00")):
                e.append(f"{where}.schedule[{i}].{k} must be a time like 01:00 (UTC)")
        for k in PRICE_KEYS:
            if k in w and _num(w[k]) is None:
                e.append(f"{where}.schedule[{i}].{k} must be a number")
    return e
