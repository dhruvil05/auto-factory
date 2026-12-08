"""Waiting for a model's cheaper hours (config `runner.off_peak`).

Some providers charge more at set hours: a price's `schedule` (see prices.py). With
`wait` on, the runner holds an agent run that would start in dearer hours until the
price drops, for at most `max_hours` from when it began to wait. Only the start is
timed: a run that begins in cheap hours may go on into dear ones.

The model a run will use isn't always known beforehand (a tool with no model map
uses its own default), so the runner remembers the model each tool last reported,
in factory/jobs/_runner/models.json.
"""

import json
import threading
from datetime import timedelta

from . import paths, usage
from . import prices as prices_mod
from .files import atomic_write

MODELS = paths.RUNNER / "models.json"
# An agent run's usual mix of tokens; only used to compare one hour's prices with another's.
MIX = {"input": 1_000_000, "cached": 800_000, "cache_write": 0, "output": 60_000}
WORTH = 0.05  # waiting must save at least this share
_lock = threading.Lock()


def level(price, when):
    return usage.cost_of(MIX, prices_mod.price_at(price, when))


def _edges(price, start, end):
    """Every time after `start`, up to `end`, at which a schedule window opens or closes (UTC)."""
    out = set()
    day = start.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    while day <= end:
        for w in price.get("schedule") or []:
            for key, default in (("from", "00:00"), ("to", "24:00")):
                try:
                    hh, mm = str(w.get(key, default)).split(":")
                    t = day + timedelta(hours=int(hh), minutes=int(mm))
                except (ValueError, AttributeError):
                    continue
                if start < t <= end:
                    out.add(t)
        day += timedelta(days=1)
    return sorted(out)


def cheaper_at(price, now, deadline):
    """(when, saving) for the earliest time up to `deadline` with the lowest price, when that
    is at least WORTH below the price now; None when waiting gains nothing. `saving` is the
    share saved, 0.5 for half price."""
    if not isinstance(price, dict) or not price.get("schedule") or deadline <= now:
        return None
    current = level(price, now)
    if current <= 0:
        return None
    best, when = current, None
    for t in _edges(price, now, deadline):
        at = level(price, t)
        if at < best - 1e-12:
            best, when = at, t
    if when is None or best > current * (1 - WORTH):
        return None
    return when, round(1 - best / current, 3)


def _models():
    try:
        data = json.loads(MODELS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def remember(harness_name, tier, model):
    """Note the model a tool really used for a tier, for the next run's price lookup."""
    if not model:
        return
    key = f"{harness_name}:{tier or ''}"
    with _lock:
        data = _models()
        if data.get(key) == model:
            return
        data[key] = model
        try:
            MODELS.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(MODELS, json.dumps(data, indent=2, sort_keys=True) + "\n")
        except OSError:
            pass  # only a hint


def price_for_run(cfg, role, tier):
    """(model, price) a run of `role` will most likely be charged at, or (None, None): the
    model mapped for its tier, else the one that tool last reported for it."""
    runner = cfg["runner"]
    name = runner["role_harness"].get(role) or runner["harness"]
    h = runner["harnesses"][name]
    for model in ((h.get("models") or {}).get(tier) if tier else None, _models().get(f"{name}:{tier or ''}")):
        price = usage.price_for(cfg["prices_usd_per_mtok"], model)
        if price:
            return model, price
    return None, None
