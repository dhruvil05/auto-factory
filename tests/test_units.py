"""Unit tests for config validation, local-env checks, routing and cost."""

import copy
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
FACTORY = PACKAGE / "template" / "factory"
sys.path.insert(0, str(FACTORY))

from factorylib import config, localenv  # noqa: E402

spec = importlib.util.spec_from_file_location("route", FACTORY / "bin" / "route.py")
route = importlib.util.module_from_spec(spec)
spec.loader.exec_module(route)


def cfg(**changes):
    c = copy.deepcopy(config.DEFAULTS)
    c["checks"] = [{"name": "tests", "cmd": "run tests", "enabled": True, "timeout": 60, "retry_on_fail": 0}]
    c.update(changes)
    return c


class ConfigTest(unittest.TestCase):
    def test_template_config_is_valid(self):
        raw = json.loads((FACTORY / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(config.validate(config._merge(config.DEFAULTS, raw)), [])
        self.assertEqual(raw, config.DEFAULTS)

    def test_rejects_rewriting_flags(self):
        for cmd in ("eslint . --fix", "prettier --write .", "jest -u", "vitest --update-snapshots"):
            c = cfg(checks=[{"name": "lint", "cmd": cmd, "enabled": True, "timeout": 60, "retry_on_fail": 0}])
            self.assertTrue(any("rewrites files" in e for e in config.validate(c)), cmd)
        ok = cfg(checks=[{"name": "lint", "cmd": "php -l app/x.php --no-fix-me", "enabled": True,
                          "timeout": 60, "retry_on_fail": 0}])
        self.assertEqual(config.validate(ok), [])

    def test_locked_protected_paths(self):
        c = cfg(protected_paths=[".github/workflows/*"])
        errors = config.validate(c)
        self.assertIn("protected_paths must keep factory/*", errors)
        self.assertIn("protected_paths must keep .claude/*", errors)

    def test_high_risk_never_auto_merges(self):
        c = cfg()
        c["routing"]["high"]["auto_merge"] = True
        self.assertTrue(any("high-risk" in e for e in config.validate(c)))

    def test_misc_errors(self):
        c = cfg(concurrency=9, shell="zsh")
        c["models"]["intake"] = "gpt"
        c["checks"].append(dict(c["checks"][0]))
        c["env"]["dev_server"] = "php artisan serve"
        c["cost_caps_usd"]["job"] = -1
        errors = " | ".join(config.validate(c))
        for needle in ("concurrency", "shell", "models.intake", "used twice", "{PORT}", "cost_caps_usd.job"):
            self.assertIn(needle, errors)

    def test_save_keeps_history(self):
        with tempfile.TemporaryDirectory() as d:
            path, hist = Path(d) / "config.json", Path(d) / "hist"
            config.save(cfg(), path, hist)
            config.save(cfg(concurrency=2), path, hist)
            self.assertEqual(json.loads(path.read_text())["concurrency"], 2)
            self.assertEqual(len(list(hist.glob("*.json"))), 1)
            with self.assertRaises(config.ConfigError):
                config.save(cfg(concurrency=0), path, hist)
            self.assertEqual(json.loads(path.read_text())["concurrency"], 2)

    def test_removed_entries_stay_removed(self):
        with tempfile.TemporaryDirectory() as d:
            path, hist = Path(d) / "config.json", Path(d) / "hist"
            c = cfg()
            del c["runner"]["harnesses"]["codex"]
            c["runner"]["harnesses"]["claude"]["models"].pop("haiku")
            del c["surface_reviewers"]["ui"]["ui"]
            config.save(c, path, hist)
            loaded = config.load(path)
            self.assertNotIn("codex", loaded["runner"]["harnesses"])
            self.assertNotIn("haiku", loaded["runner"]["harnesses"]["claude"]["models"])
            self.assertEqual(loaded["surface_reviewers"]["ui"], {"ux": "sonnet"})
            self.assertEqual(loaded["runner"]["agent_timeout_minutes"], 60)  # other keys still filled

    def test_runner_validation(self):
        c = cfg()
        c["runner"]["harness"] = "nope"
        c["runner"]["role_harness"] = {"reviewer-magic": "claude", "intake": "ghost"}
        c["runner"]["harnesses"]["deepseek"]["cmd"] = "deepseek exec"  # file prompt without {PROMPT_FILE}
        c["runner"]["harnesses"]["claude"]["models"]["opus"] = ""
        errors = " | ".join(config.validate(c))
        for needle in ("runner.harness must be one of", "unknown role 'reviewer-magic'",
                       "unknown agent tool 'ghost'", "{PROMPT_FILE}", "claude.models"):
            self.assertIn(needle, errors)

    def test_load_fills_missing_keys(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.json"
            path.write_text(json.dumps({"concurrency": 2, "env": {"migrate": "m"}}))
            c = config.load(path)
            self.assertEqual(c["concurrency"], 2)
            self.assertEqual(c["env"]["migrate"], "m")
            self.assertEqual(c["env"]["local_hosts"], ["localhost", "127.0.0.1", "::1"])


class SkillsTest(unittest.TestCase):
    """Claude Code and Codex each get a `factory` skill; both must load."""

    def frontmatter(self, path):
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), path)
        front = text.split("---", 2)[1]
        return dict(line.split(": ", 1) for line in front.strip().splitlines())

    def test_both_skills(self):
        claude = self.frontmatter(PACKAGE / "template/.claude/skills/factory/SKILL.md")
        codex = self.frontmatter(PACKAGE / "template/.agents/skills/factory/SKILL.md")
        self.assertEqual(claude["name"], "factory")
        self.assertEqual(codex["name"], "factory")
        self.assertEqual(set(codex), {"name", "description"})
        self.assertIn("$factory", codex["description"])
        yaml = (PACKAGE / "template/.agents/skills/factory/agents/openai.yaml").read_text(encoding="utf-8")
        self.assertIn("allow_implicit_invocation: false", yaml)

    def test_codex_skill_names_real_commands(self):
        text = (PACKAGE / "template/.agents/skills/factory/SKILL.md").read_text(encoding="utf-8")
        job_doc = (FACTORY / "bin" / "job.py").read_text(encoding="utf-8").split('"""')[1]
        for cmd in ("summary", "queue", "feedback", "reject", "pause", "unpause"):
            self.assertIn(f"job.py {cmd}", text)
            self.assertRegex(job_doc, rf"\n  (\w+ \| )?{cmd}\b")
        self.assertIn("run.py doctor", text)
        self.assertIn("--file <path>", job_doc)


class LocalEnvTest(unittest.TestCase):
    def test_foreign_hosts(self):
        values = localenv.parse_env(
            "DB_HOST=127.0.0.1\nREDIS_URL=redis://localhost:6379\nAPP_URL=http://app.test\n"
            "MAIL_HOST=smtp.mailgun.org\nAPI=https://api.stripe.com/v1\n# c\nexport X_SERVER=db.local.localhost\n")
        bad = localenv.foreign_hosts(values, ["localhost", "127.0.0.1", "::1"])
        self.assertEqual(sorted(bad), [("API", "api.stripe.com"), ("MAIL_HOST", "smtp.mailgun.org")])

    def test_ipv6_and_ports(self):
        self.assertTrue(localenv.is_local("[::1]", ["::1"]))
        bad = localenv.foreign_hosts({"DB_HOST": "10.0.0.5:3306"}, ["localhost"])
        self.assertEqual(bad, [("DB_HOST", "10.0.0.5")])


class RouteTest(unittest.TestCase):
    def test_low_no_surfaces(self):
        c = cfg()
        c["routing"]["low"]["auto_merge"] = True
        reviewers, auto, reason, human = route.plan(c, {"risk": "low", "surfaces": []})
        self.assertEqual((reviewers, auto, reason, human), ({"code": "haiku"}, True, None, False))

    def test_surfaces_add_reviewers_and_force_human(self):
        c = cfg()
        c["routing"]["medium"]["auto_merge"] = True
        reviewers, auto, reason, human = route.plan(c, {"risk": "medium", "surfaces": ["ui", "data"]})
        self.assertEqual(reviewers, {"code": "sonnet", "ux": "sonnet", "ui": "haiku", "data": "opus"})
        self.assertFalse(auto)
        self.assertEqual(reason, "data changes always go to a human")
        self.assertTrue(human)

    def test_light_review_skips_ux_for_ui_work(self):
        c = cfg()
        c["routing"]["low"]["light_review"] = True
        reviewers, *_ = route.plan(c, {"risk": "low", "surfaces": ["ui"]})
        self.assertEqual(reviewers, {"code": "haiku", "ui": "haiku"})
        reviewers, *_ = route.plan(c, {"risk": "low", "surfaces": ["ui", "security"]})
        self.assertEqual(reviewers, {"code": "haiku", "ui": "haiku", "security": "opus"})  # serious areas stay
        reviewers, *_ = route.plan(c, {"risk": "medium", "surfaces": ["ui"]})                # off by default
        self.assertEqual(reviewers, {"code": "sonnet", "ux": "sonnet", "ui": "haiku"})
        c["routing"]["high"]["light_review"] = True
        self.assertTrue(any("light_review can't be on" in e for e in config.validate(c)))
        c["routing"]["high"]["light_review"] = "yes"
        self.assertTrue(any("light_review must be true or false" in e for e in config.validate(c)))

    def test_high_risk(self):
        _, auto, reason, _ = route.plan(cfg(), {"risk": "high", "surfaces": []})
        self.assertEqual((auto, reason), (False, "high risk always goes to a human"))

    def test_unknown_values(self):
        with self.assertRaises(ValueError):
            route.plan(cfg(), {"risk": "huge", "surfaces": []})
        with self.assertRaises(ValueError):
            route.plan(cfg(), {"risk": "low", "surfaces": ["blockchain"]})


class UsageTest(unittest.TestCase):
    def session(self, home, name, opening, totals):
        import time as _t
        d = Path(home) / "sessions" / _t.strftime("%Y/%m/%d")
        d.mkdir(parents=True, exist_ok=True)
        f = d / name
        lines = [{"type": "turn_context", "payload": {"model": "m-1"}},
                 {"type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "UserMessage", "text": opening}}},
                 {"type": "response_item", "payload": {"type": "function_call", "arguments": "reads Job: 999-other. Role: x."}}]
        lines += [{"type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": t}}} for t in totals]
        f.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        return f

    def test_codex_session_usage_and_matching(self):
        import time as _t
        from factorylib import usage
        with tempfile.TemporaryDirectory() as home:
            os.environ["CODEX_HOME"] = home
            try:
                stamp = _t.strftime("%Y-%m-%dT%H-%M-%S")
                sid = "01a1f7f4-c054-7a33-8a7f-eced99e1b508"
                f = self.session(home, f"rollout-{stamp}-{sid}.jsonl", "Job: 001-a. Role: implementer.", [
                    {"input_tokens": 10, "cached_input_tokens": 5, "output_tokens": 1},
                    {"input_tokens": 300, "cached_input_tokens": 200, "output_tokens": 20}])
                self.assertEqual(usage.codex_usage(f), {"input": 300, "cached": 200, "cache_write": 0, "output": 20,
                                                        "model": "m-1"})          # the last running total
                self.assertEqual(usage.session_from_output(f"x\nsession id: {sid}\ny"), f)
                since = usage.started_at(f)
                both = (("Job: 001-a.",), ("Role: implementer.",))
                self.assertEqual(usage.find_codex_session(since=since, needles=both), f)
                # text after the task (a tool reading another job's files) doesn't make it that job's run
                self.assertIsNone(usage.find_codex_session(since=since, needles=(("Job: 999-other.",),)))
                self.assertIsNone(usage.find_codex_session(since=since + 10, needles=both))  # started before this run
            finally:
                os.environ.pop("CODEX_HOME", None)

    def test_claude_usage_and_prices(self):
        from factorylib import usage
        out = json.dumps({"type": "result", "usage": {"input_tokens": 100, "cache_creation_input_tokens": 50,
                                                      "cache_read_input_tokens": 850, "output_tokens": 40},
                          "modelUsage": {"claude-opus-5-5": {}}})
        u = usage.claude_usage("noise\n" + out)
        self.assertEqual(u, {"input": 1000, "cached": 850, "cache_write": 50, "output": 40, "model": "claude-opus-5-5"})
        self.assertEqual(usage.total(u), 1040)
        # cache prices default to the input price
        self.assertAlmostEqual(usage.cost_of(u, {"input": 1.0, "output": 10.0}), (1000 + 400) / 1e6)
        self.assertAlmostEqual(usage.cost_of(u, {"input": 1.0, "output": 10.0, "cache_read": 0.1, "cache_write_5m": 2.0}),
                               (100 + 85 + 100 + 400) / 1e6)
        self.assertEqual(usage.price_for({"claude-opus-5-5": 1}, "claude-opus-5-5-20261101"), 1)
        self.assertIsNone(usage.price_for({"a": 1}, None))
        # a price covers its own model and dated or versioned names of it, never another model
        prices = {"gpt-5": 1, "gpt-5-mini": 2, "deepseek-flash": 3}
        self.assertEqual(usage.price_for(prices, "gpt-5-mini"), 2)
        self.assertEqual(usage.price_for(prices, "gpt-5-mini-2026-08-07"), 2)   # the longest name wins
        self.assertEqual(usage.price_for(prices, "gpt-5-2026-08-07"), 1)
        self.assertEqual(usage.price_for(prices, "gpt-5@latest"), 1)
        self.assertIsNone(usage.price_for(prices, "gpt-5-nano"))               # no price of its own: unpriced
        self.assertIsNone(usage.price_for(prices, "gpt-50"))
        self.assertIsNone(usage.price_for(prices, "deepseek-flash-lite"))
        c = cfg(prices_usd_per_mtok={"deepseek-flash": {"input": 0.3, "output": 1.2}})
        self.assertEqual(config.validate(c), [])
        c = cfg(prices_usd_per_mtok={"deepseek-flash": {"input": 0.3}})
        self.assertTrue(any("needs input and output" in e for e in config.validate(c)))


class CostTest(unittest.TestCase):
    def test_cost_by_agent_and_partial(self):
        from factorylib import cost, paths
        with tempfile.TemporaryDirectory() as d:
            os.environ["CLAUDE_CONFIG_DIR"] = d
            try:
                sub = Path(cost.transcripts_dir()) / "session1" / "subagents"
                sub.mkdir(parents=True)
                first = {"type": "user", "message": {"role": "user", "content": "Job: 007-x. Job folder: /r/factory/jobs/007-x/."}}
                msg = {"type": "assistant", "message": {"id": "m1", "model": "claude-opus-5-5", "usage": {
                    "input_tokens": 1_000_000, "output_tokens": 0, "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0}}}
                other = {"type": "assistant", "message": {"id": "m2", "model": "claude-unknown", "usage": {
                    "input_tokens": 5, "output_tokens": 5}}}
                (sub / "agent-a.jsonl").write_text("\n".join(json.dumps(x) for x in (first, msg, msg, other)) + "\n")
                (sub / "agent-a.meta.json").write_text(json.dumps({"agentType": "implementer"}))
                (sub / "agent-b.jsonl").write_text(json.dumps({"type": "user", "message": {"content": "Job: 008-y."}}) + "\n")
                prices = {"claude-opus-5-5": {"input": 2.0, "output": 10.0, "cache_write_5m": 2.5,
                                              "cache_write_1h": 4.0, "cache_read": 0.2}}
                result = cost.job_cost("007-x", prices)
                self.assertEqual({k: result[k] for k in ("usd", "by_agent", "partial")},
                                 {"usd": 2.0, "by_agent": {"implementer": 2.0}, "partial": True})
                self.assertEqual(cost.job_cost("009-none", prices)["usd"], 0.0)
                slug = "".join(ch if ch.isalnum() else "-" for ch in str(paths.REPO))
                self.assertEqual(cost.transcripts_dir(), Path(d) / "projects" / slug)
            finally:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)


if __name__ == "__main__":
    unittest.main()
