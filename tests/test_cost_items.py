"""What keeps a job's cost down without touching its quality: waiting for a model's cheaper
hours, evidence the runner copies into each prompt, and shell rules that fit the agent's shell."""

import copy
import json
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sandbox import HERE, PY, Sandbox

FACTORY = HERE.parent / "template" / "factory"
sys.path.insert(0, str(FACTORY))

from factorylib import config, harness, offpeak  # noqa: E402

FAKE = HERE / "fake_agent.py"
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri"]
# DeepSeek's shape: the base price is the cheap one, two dearer windows on weekdays (UTC)
PEAKY = {"input": 0.5, "output": 1.0, "cache_read": 0.05,
         "schedule": [{"days": WEEKDAYS, "from": "01:00", "to": "04:00", "input": 1.0, "output": 2.0, "cache_read": 0.1},
                      {"days": WEEKDAYS, "from": "06:00", "to": "10:00", "input": 1.0, "output": 2.0, "cache_read": 0.1}]}


def utc(day, hour, minute=0):
    return datetime(2026, 11, day, hour, minute, tzinfo=timezone.utc)  # 2 November 2026 is a Monday


class OffPeakTest(unittest.TestCase):
    def test_waits_for_the_end_of_a_dearer_window(self):
        when, saving = offpeak.cheaper_at(PEAKY, utc(2, 2), utc(2, 6))
        self.assertEqual(when, utc(2, 4))
        self.assertEqual(saving, 0.5)

    def test_nothing_to_wait_for(self):
        self.assertIsNone(offpeak.cheaper_at(PEAKY, utc(2, 5), utc(2, 9)))           # already cheap
        self.assertIsNone(offpeak.cheaper_at(PEAKY, utc(2, 2), utc(2, 3, 30)))       # cheaper only after the limit
        self.assertIsNone(offpeak.cheaper_at(PEAKY, utc(7, 2), utc(7, 6)))           # Saturday: no window
        self.assertIsNone(offpeak.cheaper_at({"input": 1, "output": 2}, utc(2, 2), utc(2, 6)))  # one price all day
        self.assertIsNone(offpeak.cheaper_at(None, utc(2, 2), utc(2, 6)))            # no price for the model

    def test_a_discount_window_and_one_past_midnight(self):
        night = {"input": 1.0, "output": 2.0,
                 "schedule": [{"from": "22:00", "to": "02:00", "input": 0.4, "output": 0.8}]}
        when, saving = offpeak.cheaper_at(night, utc(2, 20), utc(3, 0))
        self.assertEqual(when, utc(2, 22))
        self.assertEqual(saving, 0.6)
        self.assertIsNone(offpeak.cheaper_at(night, utc(3, 1), utc(3, 5)))           # inside it: run

    def test_a_small_difference_is_not_worth_the_wait(self):
        nearly = {"input": 1.0, "output": 2.0, "schedule": [{"from": "00:00", "to": "06:00", "input": 1.02, "output": 2.04}]}
        self.assertIsNone(offpeak.cheaper_at(nearly, utc(2, 2), utc(2, 8)))

    def test_settings(self):
        c = copy.deepcopy(config.DEFAULTS)
        c["checks"] = [{"name": "tests", "cmd": "run tests"}]
        self.assertEqual(c["runner"]["off_peak"], {"wait": False, "max_hours": 4})
        self.assertEqual(config.validate(c), [])
        c["runner"]["off_peak"] = {"wait": True, "max_hours": 30}
        self.assertIn("runner.off_peak.max_hours must be a whole number from 1 to 24", config.validate(c))
        c["runner"]["off_peak"] = {"wait": "yes", "max_hours": 4}
        self.assertIn("runner.off_peak.wait must be true or false", config.validate(c))
        c["runner"]["off_peak"] = {"wait": False, "max_hours": 4}
        c["runner"]["harnesses"]["codex"]["shell"] = "fish"
        self.assertIn("runner.harnesses.codex.shell must be auto, powershell or bash", config.validate(c))


class PromptTest(unittest.TestCase):
    def test_shell_rules_fit_the_tools_shell(self):
        power = harness.preamble({"cmd": "codex exec", "shell": "powershell"})
        self.assertIn("`&&` and `||` don't exist", power)
        self.assertIn('write `cd "<worktree>"; <command>`', power)
        self.assertIn(r"'id=\x22topic\x22'", power)
        bash = harness.preamble({"cmd": "codex exec", "shell": "bash"})
        self.assertNotIn("PowerShell", bash)
        # Claude Code's Bash tool is bash on every system, Windows included
        self.assertEqual(harness.agent_shell({"cmd": 'claude -p --output-format json'}), "bash")
        self.assertEqual(harness.agent_shell({"cmd": '"C:/tools/claude.exe" -p'}), "bash")
        self.assertNotIn("PowerShell", harness.preamble({"cmd": "claude -p"}))
        # the same text every time for a tool, so the provider's prompt cache holds
        self.assertEqual(power, harness.preamble({"cmd": "other", "shell": "powershell"}))
        for text in (power, bash):
            self.assertIn("don't\n  retry it or look for a way around", text)
            self.assertIn('"### The change"', text)

    def test_server_lines_say_what_is_there(self):
        cfg = copy.deepcopy(config.DEFAULTS)
        job = {"id": "007-thing", "round": 2}
        none = harness.server_lines(cfg, job, "reviewer-ui", 5172)
        self.assertEqual(len(none), 1)
        self.assertIn("Dev server: none is set for this project", none[0])
        cfg["env"]["dev_server"] = "serve --port {PORT}"
        saved = list(harness._screenshots)
        try:
            harness._screenshots[:] = [True]
            lines = harness.server_lines(cfg, job, "reviewer-ui", 5172)
            self.assertIn('env.py" serve 007-thing ui` starts it on your port', lines[0])
            self.assertIn("http://127.0.0.1:5172", lines[0])
            self.assertIn('shot.py" 007-thing --role ui --path <url path>', lines[1])
            self.assertIn("/round-2/shots/<name>.png", lines[1])
            harness._screenshots[:] = [False]
            self.assertIn("Playwright isn't installed", harness.server_lines(cfg, job, "implementer", 5170)[1])
        finally:
            harness._screenshots[:] = saved

    def test_a_long_diff_is_cut_to_the_files_that_fit(self):
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args):
                return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.test", *args], cwd=tmp,
                                      check=True, capture_output=True, text=True).stdout.strip()
            git("init", "-q")
            Path(tmp, "app.txt").write_text("one\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "-m", "start")
            first = git("rev-parse", "HEAD")
            self.assertIn("Nothing changed in this range",
                          harness.change_block({"base_branch": "main"}, {"worktree": tmp}, since=first))
            Path(tmp, "app.txt").write_text("one\ntwo ``` three\n", encoding="utf-8")
            Path(tmp, "big.txt").write_text("".join(f"line {i} of a generated file\n" for i in range(900)), encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "-m", "more")
            block = harness.change_block({"base_branch": "main"}, {"worktree": tmp}, since=first)
            self.assertIn(f"Range `{first}..HEAD`; HEAD is `{git('rev-parse', 'HEAD')}`.", block)
            self.assertIn("2 files changed", block)
            self.assertIn("+two ``` three", block)
            self.assertIn("````diff\n", block)                      # a fence longer than the one in the diff
            self.assertNotIn("line 500 of a generated file", block)
            self.assertIn("Left out, too long to copy: `big.txt`", block)
            self.assertIn(f'`git diff {first}..HEAD -- "<path>"`', block)
            # no worktree, or a range git can't read: the agent looks for itself, as before
            self.assertIsNone(harness.change_block({"base_branch": "main"}, {"worktree": tmp + "-gone"}))
            self.assertIsNone(harness.change_block({"base_branch": "main"}, {"worktree": tmp}, since="0" * 40))


class RunnerCase(unittest.TestCase):
    def make(self, plan=None, **runner):
        self.sb = Sandbox()
        cfg = self.sb.config()
        cfg["runner"]["harnesses"]["fake"] = {"cmd": f'"{PY}" "{FAKE}"', "prompt": "stdin", "output": "claude-json",
                                              "model_flag": "", "models": {t: "fake-peaky" for t in config.MODELS},
                                              "verified": True}
        cfg["runner"]["harness"] = "fake"
        cfg["runner"].update(runner)
        self.sb.write_config(cfg)
        if plan is not None:
            p = self.sb.tmp / "plan.json"
            p.write_text(json.dumps(plan), encoding="utf-8")
            self.sb.env["FAKE_AGENT_PLAN"] = str(p)

    def tearDown(self):
        if hasattr(self, "sb"):
            self.sb.script("run", "stop", "--now", check=False)
            self.sb.close()

    def prompt(self, job_id, name):
        return (self.sb.jobdir(job_id) / "runs" / f"{name}.prompt.md").read_text(encoding="utf-8")


class EvidenceTest(RunnerCase):
    def test_each_role_gets_the_files_and_the_change_it_judges(self):
        self.make(plan={"1": {"reviews": {"code": ["CHANGES", "PASS"]}}})
        self.sb.add_issue(1, "Add a status filter to orders")
        out = self.sb.script("run").stdout
        jid = "001-add-a-status-filter"
        job = self.sb.jobjson(jid)
        self.assertEqual((job["stage"], job["round"]), ("needs-human", 2), out)
        roles = [json.loads(p.read_text(encoding="utf-8"))["role"]
                 for p in sorted((self.sb.jobdir(jid) / "runs").glob("*.json"))]
        self.assertEqual(roles, ["intake", "spec-writer", "implementer", "reviewer-code", "implementer",
                                 "reviewer-code", "approver"])
        # the implementer: its settings, and that there is no dev server here (not found out by failing)
        first = self.prompt(jid, "003-implementer")
        self.assertIn("### Settings (from factory/config.json: use these, don't read that file)", first)
        self.assertIn("- protected_paths: `factory/*`, `.claude/*`", first)
        self.assertIn("- checks the gate runs: `tests`: ", first)
        self.assertIn("- diff_budget (low risk): 300 changed lines, 10 files", first)
        self.assertIn("Dev server: none is set for this project", first)
        self.assertNotIn("### The change", first.split("\n## This job\n")[1])
        # round 1's reviewer: the gate's result and the whole change
        review = self.prompt(jid, "004-reviewer-code").split("\n## This job\n")[1]
        self.assertIn("### round-1/checks.md\n\n```markdown\nGATE: PASS", review)
        self.assertIn("### The change\n\nRange `origin/main...HEAD`; HEAD is `", review)
        self.assertIn("+change 1", review)
        self.assertNotIn("Dev server", review)                      # the code reviewer has no port
        # round 2's implementer: the review that asked for changes, and its own notes
        second = self.prompt(jid, "005-implementer").split("\n## This job\n")[1]
        self.assertIn("Round 1 reviews are in round-1/. Address every VERDICT: CHANGES.", second)
        self.assertIn("### round-1/review-code.md\n\n```markdown\nVERDICT: CHANGES", second)
        self.assertIn("### impl.md\n\n```markdown\nSTATUS: READY", second)
        # round 2's reviewer: only what came after the commit it reviewed, plus its own last review
        again = self.prompt(jid, "006-reviewer-code").split("\n## This job\n")[1]
        sha = again.split("Previous review: round 1 at ", 1)[1].split(".", 1)[0]
        self.assertIn(f"### The change\n\nRange `{sha}..HEAD`; HEAD is `", again)
        self.assertIn("+change 2", again)
        self.assertNotIn("+change 1", again.split("### The change")[1])
        self.assertIn("### round-1/review-code.md", again)
        self.assertIn("### round-2/checks.md", again)
        # the approver: intake's scope, the round's gate result and reviews, and the change
        approver = self.prompt(jid, "007-approver").split("\n## This job\n")[1]
        for name in ("intake.md", "spec.md", "impl.md", "round-2/checks.md", "round-2/review-code.md"):
            self.assertIn(f"### {name}\n", approver)
        self.assertIn("### The change\n\nRange `origin/main...HEAD`", approver)
        self.assertIn("+change 2", approver)
        self.assertNotIn("### round-1/review-code.md", approver)


class WaitTest(RunnerCase):
    def peak_now(self):
        """A price that is dearer from an hour ago until two hours from now (UTC)."""
        now = datetime.now(timezone.utc)
        return {"input": 1.0, "output": 2.0,
                "schedule": [{"from": (now - timedelta(hours=1)).strftime("%H:%M"),
                              "to": (now + timedelta(hours=2)).strftime("%H:%M"), "input": 2.0, "output": 4.0}]}

    def start(self):
        self.proc = subprocess.Popen([PY, str(self.sb.repo / "factory" / "bin" / "run.py"), "1"], cwd=str(self.sb.repo),
                                     env=self.sb.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(self.finish)

    def finish(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.communicate()

    def wait_for(self, what, check, seconds=90):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(0.3)
        self.fail(f"timed out waiting for {what}")

    def test_a_run_waits_in_dearer_hours_until_run_now(self):
        self.make(off_peak={"wait": True, "max_hours": 4})
        cfg = self.sb.config()
        cfg["prices_usd_per_mtok"] = {"fake-peaky": self.peak_now()}
        self.sb.write_config(cfg)
        self.sb.add_issue(1, "Tiny change")
        self.start()
        runs = self.sb.jobdir("001-tiny-change") / "runs"
        mark = runs / "intake.waiting"
        self.wait_for("the intake run to wait", mark.exists)
        time.sleep(4)                                                  # it stays waiting: no agent started
        self.assertEqual(list(runs.glob("*.json")), [])
        note = json.loads(mark.read_text(encoding="utf-8"))
        self.assertEqual((note["role"], note["model"], note["saving"]), ("intake", "fake-peaky", 0.5))
        self.assertGreater(note["until"], datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.assertEqual(self.sb.jobjson("001-tiny-change")["stage"], "intake")
        self.assertIn("runs now", self.sb.job("run-now", "1").stdout)
        out, _ = self.proc.communicate(timeout=240)
        job = self.sb.jobjson("001-tiny-change")
        self.assertEqual(job["stage"], "needs-human", out)             # the whole job ran, none of its steps waited
        self.assertIn("intake waits for cheaper hours, until ", out)
        self.assertEqual(out.count("waits for cheaper hours"), 1)
        self.assertFalse(mark.exists())

    def test_nothing_waits_when_the_setting_is_off_or_the_wait_is_too_long(self):
        self.make()                                                    # off: the default
        cfg = self.sb.config()
        cfg["prices_usd_per_mtok"] = {"fake-peaky": self.peak_now()}
        self.sb.write_config(cfg)
        self.sb.add_issue(1, "Tiny change")
        out = self.sb.script("run", "1").stdout
        self.assertEqual(self.sb.jobjson("001-tiny-change")["stage"], "needs-human", out)
        self.assertNotIn("cheaper hours", out)
        cfg = self.sb.config()                                         # on, but cheaper hours are 2 h away and the limit is 1 h
        cfg["runner"]["off_peak"] = {"wait": True, "max_hours": 1}
        self.sb.write_config(cfg)
        self.sb.add_issue(2, "Another change")
        out = self.sb.script("run", "2").stdout
        self.assertEqual(self.sb.jobjson("002-another-change")["stage"], "needs-human", out)
        self.assertNotIn("cheaper hours", out)

    def test_pausing_a_waiting_job_ends_the_wait(self):
        self.make(off_peak={"wait": True, "max_hours": 4})
        cfg = self.sb.config()
        cfg["prices_usd_per_mtok"] = {"fake-peaky": self.peak_now()}
        self.sb.write_config(cfg)
        self.sb.add_issue(1, "Tiny change")
        self.start()
        mark = self.sb.jobdir("001-tiny-change") / "runs" / "intake.waiting"
        self.wait_for("the intake run to wait", mark.exists)
        self.sb.job("pause", "1")
        out, _ = self.proc.communicate(timeout=60)
        self.assertIn("intake was waiting for cheaper hours; paused", out)
        self.assertFalse(mark.exists())
        self.assertFalse((self.sb.jobdir("001-tiny-change") / "runs" / "stopped.md").exists())


if __name__ == "__main__":
    unittest.main()
