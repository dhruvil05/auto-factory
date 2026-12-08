"""API-equivalent cost of a job's agents, read from Claude Code's transcripts.

Claude Code keeps each subagent's messages under
<config>/projects/<project>/<session>/subagents/agent-<id>.jsonl, with an
agent-<id>.meta.json beside it that names the agent type. Every factory prompt
starts with `Job: <id>.`, which ties a transcript to its job. The format isn't a
documented interface, so anything unexpected makes the cost partial, never an error.
"""

import json
import os
import re
import time
from pathlib import Path

from . import jobs, paths, prices as price_list, usage
from .files import atomic_write


def transcripts_dir():
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return base / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(paths.REPO))


def _prompt(line):
    content = json.loads(line).get("message", {}).get("content", "")
    if isinstance(content, str):
        return content
    return " ".join(b.get("text", "") for b in content if isinstance(b, dict))


def _price(prices, model):
    return usage.price_for(prices, model)


LIVE_FRESH = 30  # seconds: a .live file the runner stopped rewriting is left over, not running


def _backfill(rec_file, rec):
    """Records written before the runner kept exact usage (or its usage by time): read what is
    missing from the Codex session the log names, once, and save it in the record."""
    if ("usage" in rec and "usage_by_time" in rec) or rec.get("harness") is None:
        return rec.get("usage")
    session = None
    try:
        log = paths.job_dir(rec_file.parent.parent.name) / (rec.get("log") or "")
        if log.is_file():
            with log.open(encoding="utf-8", errors="replace") as f:
                session = usage.session_from_output(f.read(8192))
    except OSError:
        session = None
    if "usage" not in rec:
        found = usage.codex_usage(session) if session else None
        rec["usage"] = found
        if found:
            rec["tokens"] = usage.total(found)
    rec["usage_by_time"] = usage.codex_timeline(session) if session else None
    found = rec["usage"]
    try:
        atomic_write(rec_file, json.dumps(rec, indent=2) + "\n")
    except OSError:
        pass
    return found


def estimate(rec, u, p, running=False):
    """USD for a run from its tokens and price `p`. A run with usage by time is priced slot by
    slot (prices that change by the hour); otherwise at the price in force when it started."""
    slots = rec.get("usage_by_time")
    if isinstance(slots, dict) and slots:
        return sum(usage.cost_of(b, price_list.price_at(p, f"{k}:00Z")) for k, b in slots.items()
                   if isinstance(b, dict))
    return usage.cost_of(u, price_list.price_at(p, jobs.now() if running else rec.get("started")))


def _model(rec, u):
    return (u or {}).get("model") or (rec.get("model") if rec.get("model") not in (None, "(tool default)") else None)


def run_cost(rec, u, prices, running=False):
    """(usd, "reported" | "estimated") for one run, or (None, None) when it can't be priced.
    In order: what the tool reported; the estimate kept when the run finished; an estimate
    from today's prices (a run that had no price then, or one still going)."""
    if isinstance(rec.get("cost_usd"), (int, float)):
        return rec["cost_usd"], "reported"
    if not running and isinstance(rec.get("est_usd"), (int, float)):
        return rec["est_usd"], "estimated"
    p = _price(prices, _model(rec, u)) if u else None
    return (estimate(rec, u, p, running), "estimated") if p else (None, None)


def frozen(rec, u, prices):
    """(est_usd, priced_with) to keep in a finished run's record, or (None, None) when the tool
    reported its cost, left no token counts, or its model has no price. Kept so that a later
    price change doesn't rewrite what past work cost; `job.py reprice` applies new prices."""
    if isinstance(rec.get("cost_usd"), (int, float)) or not u:
        return None, None
    model = _model(rec, u)
    p = _price(prices, model)
    if not p:
        return None, None
    used = {k: p[k] for k in price_list.PRICE_KEYS if k in p}
    used.update(model=model, on=jobs.now()[:10], by_hour=bool(p.get("schedule")))
    return round(estimate(rec, u, p), 6), used


def _records(job_id):
    runs = paths.job_dir(job_id) / "runs"
    for f in sorted(runs.glob("*.json")) if runs.exists() else []:
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("role"):
            yield f, rec


def reprice(job_id, prices):
    """Work every finished run's estimate out again from its tokens and today's prices.
    Returns how many runs changed."""
    changed = 0
    for f, rec in _records(job_id):
        est, used = frozen(rec, rec.get("usage"), prices)
        if est is not None and (rec.get("est_usd") != est or rec.get("priced_with") != used):
            rec["est_usd"], rec["priced_with"] = est, used
            atomic_write(f, json.dumps(rec, indent=2) + "\n")
            changed += 1
    return changed


def runs_spend(job_id, prices, since):
    """(usd of every finished run, usd of the runs started at or after `since`, whether a run
    since then has no cost). `since` is an aware datetime."""
    total, recent, unknown = 0.0, 0.0, False
    for _, rec in _records(job_id):
        started = price_list.parse_time(rec.get("started"))
        is_recent = bool(started and started >= since)
        usd, _ = run_cost(rec, rec.get("usage"), prices)
        if usd is None:
            unknown = unknown or (is_recent and bool(rec.get("usage")))  # tokens, but no price for them
            continue
        total += usd
        recent += usd if is_recent else 0.0
    return total, recent, unknown


def runner_summary(job_id, prices):
    """Tokens and cost of the agents the runner started (runs/*.json), plus the ones running now
    (runs/*.live). Cost comes from the tool when it reports one (Claude Code), else from the
    tokens and Settings → Prices."""
    runs = paths.job_dir(job_id) / "runs"
    agents, live, unpriced = {}, [], set()
    totals = {"input": 0, "cached": 0, "output": 0, "total": 0}
    usd, reported, estimated, partial, count = 0.0, 0.0, 0.0, False, 0
    recs = []
    for f in sorted(runs.glob("*.json")) if runs.exists() else []:
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            partial = True
            continue
        if isinstance(rec, dict) and rec.get("role"):
            recs.append((f.stem, rec, _backfill(f, rec), False))
    done = {stem for stem, *_ in recs}
    now = time.time()
    for f in sorted(runs.glob("*.live")) if runs.exists() else []:
        try:
            if f.stem in done or now - f.stat().st_mtime > LIVE_FRESH:
                continue
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        recs.append((f.stem, rec, rec.get("usage"), True))
    for stem, rec, u, running in recs:
        role = rec.get("role", "agent")
        a = agents.setdefault(role, {"runs": 0, "tokens": 0, "input": 0, "cached": 0, "output": 0,
                                     "usd": 0.0, "priced": True, "model": None, "exact": True,
                                     "reported": 0.0, "estimated": 0.0})
        a["runs"] += 1
        count += 1
        model = _model(rec, u)
        a["model"] = model or a["model"]
        if u:
            tok = usage.total(u)
            for k in ("input", "cached", "output"):
                a[k] += u.get(k) or 0
                totals[k] += u.get(k) or 0
        else:
            tok = rec.get("tokens") if isinstance(rec.get("tokens"), int) else 0
            a["exact"] = a["exact"] and running  # an old count without cached input is too low
        a["tokens"] += tok
        totals["total"] += tok
        cost, kind = run_cost(rec, u, prices, running)
        if cost is None and u:
            unpriced.add(model or rec.get("harness") or "unknown model")
        if cost is None:
            if not running:
                partial = True
                a["priced"] = False
        else:
            usd += cost
            a["usd"] += cost
            a[kind] += cost
            if kind == "reported":
                reported += cost
            else:
                estimated += cost
        if running:
            live.append({"role": role, "started": rec.get("started"), "tokens": tok,
                         "usd": round(cost, 4) if cost is not None else None, "model": model})
    for a in agents.values():
        for k in ("usd", "reported", "estimated"):
            a[k] = round(a[k], 5)
        a["source"] = ("mixed" if a["reported"] and a["estimated"] else "reported" if a["reported"]
                       else "estimated" if a["estimated"] else None)
    return {"usd": usd, "partial": partial, "runs": count, "agents": agents, "tokens": totals,
            "live": live, "unpriced": sorted(unpriced), "reported_usd": reported, "estimated_usd": estimated}


def runner_costs(job_id, prices=None):
    """(total, {role: usd}, partial) for the runner's agent calls."""
    s = runner_summary(job_id, prices or {})
    return s["usd"], {r: a["usd"] for r, a in s["agents"].items() if a["priced"] or a["usd"]}, s["partial"]


def _result(total, by_agent, partial, summary):
    return {"usd": round(total, 2), "by_agent": {k: round(v, 2) for k, v in by_agent.items()}, "partial": partial,
            "exact_usd": round(total, 5), "tokens": summary["tokens"], "agents": summary["agents"],
            "live": summary["live"], "unpriced": summary["unpriced"],
            "reported_usd": round(summary["reported_usd"], 5), "estimated_usd": round(summary["estimated_usd"], 5)}


def job_cost(job_id, prices, transcripts=True):
    """The job's cost and tokens. transcripts=False skips Claude Code's transcripts (the /factory
    skill's agents): cheap enough for the dashboard to call every few seconds."""
    needle = f"Job: {job_id}."
    summary = runner_summary(job_id, prices)
    total, partial = summary["usd"], summary["partial"]
    by_agent = {r: a["usd"] for r, a in summary["agents"].items() if a["priced"] or a["usd"]}
    root = transcripts_dir()
    if not transcripts or not root.exists():
        return _result(total, by_agent, partial, summary)
    for path in root.glob("*/subagents/agent-*.jsonl"):
        try:
            with path.open(encoding="utf-8", errors="replace") as f:
                first = f.readline()
                if not first or needle not in _prompt(first):
                    continue
                usage = {}
                for line in f:
                    entry = json.loads(line)
                    msg = entry.get("message")
                    if entry.get("type") == "assistant" and isinstance(msg, dict) and msg.get("usage"):
                        usage[msg.get("id") or len(usage)] = (msg.get("model", ""), msg["usage"])
            meta = path.with_name(path.stem + ".meta.json")
            agent = json.loads(meta.read_text(encoding="utf-8")).get("agentType", "agent") if meta.exists() else "agent"
        except (OSError, ValueError):
            partial = True
            continue
        cost = 0.0
        for model, u in usage.values():
            p = _price(prices, model)
            if p is None:
                partial = True
                continue
            write_1h = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)
            write_5m = u.get("cache_creation_input_tokens", 0) - write_1h
            cost += (u.get("input_tokens", 0) * p["input"] + u.get("output_tokens", 0) * p["output"]
                     + write_5m * p.get("cache_write_5m", p["input"]) + write_1h * p.get("cache_write_1h", p["input"])
                     + u.get("cache_read_input_tokens", 0) * p.get("cache_read", p["input"])) / 1e6
        total += cost
        summary["estimated_usd"] += cost  # worked out from the transcript's tokens and Prices
        by_agent[agent] = round(by_agent.get(agent, 0.0) + cost, 4)
    return _result(total, by_agent, partial, summary)
