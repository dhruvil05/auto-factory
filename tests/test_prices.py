"""Prices from public lists, prices by the hour, and costs worked out turn by turn."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

FACTORY = Path(__file__).resolve().parents[1] / "template" / "factory"
sys.path.insert(0, str(FACTORY))

from factorylib import config, harness, prices, usage  # noqa: E402

PEAK = {"prompt": "0.0000003", "completion": "0.0000012", "input_cache_read": "0.000000006"}
OPENROUTER = {"data": [
    {"id": "deepseek/deepseek-v4.1-flash-1017", "name": "DeepSeek V4.1 Flash", "pricing": {
        "prompt": "0.00000015", "completion": "0.0000006", "input_cache_read": "0.000000003",
        "overrides": [
            {"utc_days": ["saturday", "sunday"], "prompt": "0.00000015", "completion": "0.0000006",
             "input_cache_read": "0.000000003"},                       # same as base: dropped
            {"utc_days": ["monday", "tuesday", "wednesday", "thursday", "friday"], "utc_start": 100, "utc_end": 400, **PEAK},
            {"utc_days": ["monday", "tuesday", "wednesday", "thursday", "friday"], "utc_start": 2200, "utc_end": 0, **PEAK}]}},
    {"id": "openai/gpt-x", "pricing": {"prompt": "0.000002", "completion": "0.000008"}},
    {"id": "broken", "pricing": {"prompt": "free"}},
]}
LITELLM = {
    "sample_spec": {"mode": "chat"},
    "deepseek-flash": {"input_cost_per_token": 3e-7, "output_cost_per_token": 1.2e-6,
                       "cache_read_input_token_cost": 6e-9, "litellm_provider": "deepseek", "mode": "chat"},
    "text-embedding-x": {"input_cost_per_token": 1e-8, "output_cost_per_token": 0, "mode": "embedding"},
}


class ListsTest(unittest.TestCase):
    def test_openrouter_entries_keep_peak_hours(self):
        e = {x["id"]: x for x in prices.from_openrouter(OPENROUTER)}
        self.assertNotIn("broken", e)
        d = e["deepseek/deepseek-v4.1-flash-1017"]
        self.assertEqual((d["input"], d["cache_read"], d["output"]), (0.15, 0.003, 0.6))
        self.assertEqual(d["schedule"], [
            {"days": ["mon", "tue", "wed", "thu", "fri"], "from": "01:00", "to": "04:00",
             "input": 0.3, "output": 1.2, "cache_read": 0.006},
            {"days": ["mon", "tue", "wed", "thu", "fri"], "from": "22:00", "to": "24:00",
             "input": 0.3, "output": 1.2, "cache_read": 0.006}])
        self.assertNotIn("schedule", e["openai/gpt-x"])

    def test_litellm_entries_are_chat_models_only(self):
        e = {x["id"]: x for x in prices.from_litellm(LITELLM)}
        self.assertEqual(sorted(e), ["deepseek-flash"])
        self.assertEqual((e["deepseek-flash"]["input"], e["deepseek-flash"]["output"]), (0.3, 1.2))
        self.assertEqual(e["deepseek-flash"]["provider"], "deepseek")

    def test_litellm_deepseek_gets_its_cheaper_hours(self):
        # LiteLLM lists DeepSeek's peak price only; off-peak is half, outside the peak hours
        e = prices.with_known_hours(prices.from_litellm(LITELLM)[0])
        self.assertEqual((e["input"], e["output"]), (0.15, 0.6))
        self.assertEqual([(w["from"], w["to"], w["input"], w["output"]) for w in e["schedule"]],
                         [("01:00", "04:00", 0.3, 1.2), ("06:00", "10:00", 0.3, 1.2)])
        p = prices.as_price(e)
        self.assertEqual(prices.price_at(p, "2026-11-30T13:04:00Z")["input"], 0.15)  # Monday, off-peak
        self.assertEqual(prices.price_at(p, "2026-11-30T07:00:00Z")["input"], 0.3)   # Monday, peak
        self.assertEqual(prices.price_at(p, "2026-11-29T07:00:00Z")["input"], 0.15)  # Sunday
        other = {"list": "litellm", "provider": "azure_ai", "input": 0.3, "output": 1.2}
        self.assertIs(prices.with_known_hours(other), other)                     # other providers: as listed
        listed = {"list": "openrouter", "provider": "deepseek", "input": 0.3, "output": 1.2}
        self.assertIs(prices.with_known_hours(listed), listed)                   # OpenRouter has its own hours

    def test_search_and_lookup_use_a_cache_and_survive_a_failed_download(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(prices, "CACHE", Path(d)), \
                mock.patch.object(prices, "_fetch", side_effect=[OPENROUTER, LITELLM]) as fetch:
            found, lists, errors = prices.search("deepseek-flash")
            self.assertEqual(errors, [])
            self.assertEqual(fetch.call_count, 2)
            ids = [f["source"] for f in found]
            self.assertEqual(set(ids), {"litellm:deepseek-flash", "openrouter:deepseek/deepseek-v4.1-flash-1017"})
            self.assertEqual(ids[0], "litellm:deepseek-flash")                  # the exact name first
            self.assertEqual(prices.search("gpt")[0][0]["id"], "openai/gpt-x")  # from the copy on disk
            self.assertEqual(fetch.call_count, 2)
            entry = prices.lookup("openrouter:deepseek/deepseek-v4.1-flash-1017")
            p = prices.as_price(entry)
            self.assertEqual(p["source"], "openrouter:deepseek/deepseek-v4.1-flash-1017")
            self.assertEqual(len(p["schedule"]), 2)
            self.assertEqual(config.validate(dict(config.DEFAULTS, prices_usd_per_mtok={"deepseek-flash": p},
                                                  checks=[{"name": "t", "cmd": "x", "enabled": True,
                                                           "timeout": 60, "retry_on_fail": 0}])), [])
        with tempfile.TemporaryDirectory() as d, mock.patch.object(prices, "CACHE", Path(d)), \
                mock.patch.object(prices, "_fetch", side_effect=OSError("offline")):
            found, _, errors = prices.search("deepseek")
            self.assertEqual(found, [])
            self.assertEqual(len(errors), 2)                                    # said, not raised


class PriceByTimeTest(unittest.TestCase):
    P = {"input": 0.15, "cache_read": 0.003, "output": 0.6, "schedule": [
        {"days": ["mon", "tue", "wed", "thu", "fri"], "from": "01:00", "to": "04:00", "input": 0.3, "output": 1.2, "cache_read": 0.006},
        {"days": ["mon"], "from": "22:00", "to": "02:00", "input": 9}]}     # wraps past midnight

    def test_price_at(self):
        at = lambda t: prices.price_at(self.P, t)["input"]
        self.assertEqual(at("2026-12-01T02:30:00Z"), 0.3)    # Tuesday, peak
        self.assertEqual(at("2026-12-01T04:00:00Z"), 0.15)   # the window's end is not in it
        self.assertEqual(at("2026-12-05T02:30:00Z"), 0.15)   # Saturday
        self.assertEqual(at("2026-11-30T23:00:00Z"), 9)      # Monday, the wrapping window
        self.assertEqual(at("not a time"), 0.15)

    def test_schedule_rules(self):
        bad = prices.check_schedule("p", [{"days": ["funday"], "from": "1am", "to": "25:00", "input": "x"}])
        self.assertEqual(len(bad), 4)
        self.assertEqual(prices.check_schedule("p", [{"from": "00:00", "to": "24:00"}]), [])

    def test_a_run_is_priced_slot_by_slot(self):
        from factorylib import cost
        u = {"input": 2_000_000, "cached": 0, "cache_write": 0, "output": 0}
        rec = {"started": "2026-12-01T03:50:00Z", "usage_by_time": {
            "2026-12-01T03:45": {"input": 1_000_000, "cached": 0, "cache_write": 0, "output": 0},   # peak
            "2026-12-01T04:00": {"input": 1_000_000, "cached": 0, "cache_write": 0, "output": 0}}}  # after it
        self.assertAlmostEqual(cost.estimate(rec, u, self.P), 0.3 + 0.15)
        self.assertAlmostEqual(cost.estimate({"started": "2026-12-01T04:30:00Z"}, u, self.P), 0.3)  # no slots


class TimelineTest(unittest.TestCase):
    def test_codex_turns_by_slot_add_up_to_the_totals(self):
        lines = []
        for ts, i, c, o in (("2026-12-01T03:58:00.1Z", 100, 60, 10), ("2026-12-01T04:01:00Z", 250, 160, 30),
                            ("2026-12-01T04:20:00Z", 400, 300, 40)):
            lines.append({"timestamp": ts, "type": "event_msg", "payload": {"type": "token_count", "info": {
                "total_token_usage": {"input_tokens": i, "cached_input_tokens": c, "output_tokens": o}}}})
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.jsonl"
            f.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
            t = usage.codex_timeline(f)
        self.assertEqual(t, {
            "2026-12-01T03:45": {"input": 100, "cached": 60, "cache_write": 0, "output": 10},
            "2026-12-01T04:00": {"input": 150, "cached": 100, "cache_write": 0, "output": 20},
            "2026-12-01T04:15": {"input": 150, "cached": 140, "cache_write": 0, "output": 10}})
        self.assertEqual(usage.slot_of("2026-12-01T13:44:59Z"), "2026-12-01T13:30")


class ReportedCostTest(unittest.TestCase):
    def test_cost_pattern(self):
        out = "turn 1 Cost: $0.0100\n...\nTotal Cost: $1,234.50 (session)\n"
        self.assertEqual(harness.reported_cost(r"Cost: \$([0-9.,]+)", out), 1234.5)
        self.assertIsNone(harness.reported_cost(r"Spent ([0-9.]+)", out))
        cfg = dict(config.DEFAULTS, checks=[{"name": "t", "cmd": "x", "enabled": True, "timeout": 60, "retry_on_fail": 0}])
        cfg = json.loads(json.dumps(cfg))
        cfg["runner"]["harnesses"]["claude"]["cost_pattern"] = "Cost: (no group"
        self.assertTrue(any("cost_pattern" in e for e in config.validate(cfg)))
        cfg["runner"]["harnesses"]["claude"]["cost_pattern"] = r"in ([0-9.]+) out ([0-9.]+)"
        self.assertTrue(any("exactly one" in e for e in config.validate(cfg)))
        cfg["runner"]["harnesses"]["claude"]["cost_pattern"] = r"Cost: \$([0-9.]+)"
        self.assertEqual(config.validate(cfg), [])


if __name__ == "__main__":
    unittest.main()
