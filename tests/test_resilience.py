"""Things that go wrong around the factory, and must not take it down: a damaged job file,
GitHub failing in the middle of a stage change, a command that sleeps while holding a lock."""

import json
import subprocess
import time
import unittest

from sandbox import PY, Sandbox

PASS_REVIEW = "VERDICT: PASS\n\n## Summary\n- fine\n"
APPROVE = "APPROVE\n\n## Summary\n- good\n"


class ResilienceTest(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()
        self.sb.add_issue(1, "Add a status filter to orders")
        self.job_id = self.sb.job("create", "1").stdout.strip()

    def tearDown(self):
        self.sb.close()

    def kept(self):
        return self.sb.repo / ".git" / "auto-factory" / "jobs" / f"{self.job_id}.json"

    def comments(self, start):
        return [c["body"] for c in self.sb.gh()["issues"]["1"]["comments"] if start in c["body"]]

    def gh_flag(self, **flags):
        s = self.sb.gh()
        s.update(flags)
        self.sb.put_gh(s)

    # -- damaged job files --
    def test_a_job_json_cut_short_is_written_again_and_nothing_is_held(self):
        cfg = self.sb.config()
        cfg["routing"]["low"]["auto_merge"] = True
        self.sb.write_config(cfg)
        self.sb.intake(self.job_id)
        self.sb.script("route", self.job_id)
        (self.sb.jobdir(self.job_id) / "job.json").write_text('{"id": "001-add', encoding="utf-8")  # a crash mid-write
        self.assertIn("resume\t1", self.sb.job("queue").stdout)           # still listed, from the factory's copy
        self.sb.job("advance", self.job_id, "spec")
        job = self.sb.jobjson(self.job_id)
        self.assertEqual(job["stage"], "spec")
        self.assertTrue(job["auto_merge"])                               # damage isn't tampering
        warnings = (self.sb.jobdir(self.job_id) / "runs" / "warnings.md").read_text(encoding="utf-8")
        self.assertIn("job.json couldn't be read; it was written again", warnings)

    def test_one_unreadable_job_does_not_stop_the_others(self):
        cfg = self.sb.config()
        cfg["concurrency"] = 3
        self.sb.write_config(cfg)
        self.sb.add_issue(2, "Second thing")
        second = self.sb.job("create", "2").stdout.strip()
        self.sb.add_issue(3, "Third thing")
        (self.sb.jobdir(self.job_id) / "job.json").write_text("", encoding="utf-8")
        self.kept().write_text("", encoding="utf-8")                      # both copies gone
        rows = self.sb.job("queue").stdout
        self.assertIn(f"resume\t2\t{second}", rows)                       # the healthy job goes on
        # the damaged job could be any issue's: nothing new starts until it is dealt with
        self.assertIn(f"hold\t3\t-\t-\ta job file is damaged ({self.job_id})", rows)
        self.assertIn("job.json is damaged", self.sb.job("create", "3", check=False).stderr)
        res = self.sb.job("advance", self.job_id, "spec", check=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("job.json couldn't be read", res.stderr)            # said plainly, no traceback
        self.assertNotIn("Traceback", res.stderr)
        self.sb.job("summary")                                            # lists the others
        state = self.sb.run([PY, "-c", "import json,sys; sys.path.insert(0, sys.argv[1]); import serve; "
                             "s = serve.state(); print(json.dumps([[j['id'] for j in s['jobs']], s['broken_jobs']]))",
                             str(self.sb.repo / "factory" / "bin")]).stdout
        ids, broken = json.loads(state)
        self.assertEqual(ids, [second])
        self.assertEqual([b["id"] for b in broken], [self.job_id])

    # -- GitHub failing in the middle of a move --
    def test_a_move_that_failed_after_its_comment_does_not_comment_twice(self):
        self.sb.intake(self.job_id, decision="NEEDS-INFO")
        self.gh_flag(fail_label=True)                                     # the comment goes out, the label doesn't
        res = self.sb.job("advance", self.job_id, "needs-info", check=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self.sb.jobjson(self.job_id)["stage"], "intake")
        self.assertEqual(len(self.comments("Factory intake: NEEDS-INFO")), 1)
        self.gh_flag(fail_label=False)
        self.sb.job("advance", self.job_id, "needs-info")                 # the same move again
        self.assertEqual(self.sb.jobjson(self.job_id)["stage"], "needs-info")
        self.assertEqual(len(self.comments("Factory intake: NEEDS-INFO")), 1)
        self.assertIn("factory:needs-info", [lb["name"] for lb in self.sb.gh()["issues"]["1"]["labels"]])

    def test_starting_the_spec_fails_cleanly_and_works_the_next_time(self):
        self.sb.intake(self.job_id)
        self.sb.script("route", self.job_id)
        self.gh_flag(fail_comment=True)                                   # the worktree is made, then GitHub fails
        self.assertNotEqual(self.sb.job("advance", self.job_id, "spec", check=False).returncode, 0)
        job = self.sb.jobjson(self.job_id)
        self.assertEqual(job["stage"], "intake")
        self.assertFalse((self.sb.repo / ".worktrees" / self.job_id).exists())   # nothing half-made is left
        self.gh_flag(fail_comment=False)
        self.sb.job("advance", self.job_id, "spec")
        job = self.sb.jobjson(self.job_id)
        self.assertEqual(job["stage"], "spec")
        self.assertEqual(len(self.comments("Factory intake: ACCEPT")), 1)
        branch = self.sb.git(job["worktree"], "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        self.assertEqual(branch, job["branch"])

    # -- locks --
    def test_wait_does_not_keep_its_locks_while_it_sleeps(self):
        self.sb.to_review(self.job_id)
        self.sb.write(self.job_id, "round-1/review-code.md", PASS_REVIEW)
        self.sb.job("advance", self.job_id, "approve")
        self.sb.write(self.job_id, "decision.md", APPROVE)
        self.assertIn("held for your merge", self.sb.job("merge", self.job_id).stdout)   # needs-human, with a PR
        waiting = subprocess.Popen([PY, str(self.sb.repo / "factory" / "bin" / "job.py"), "wait", "--timeout", "40"],
                                   cwd=str(self.sb.repo), env=self.sb.env, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True)
        try:
            time.sleep(6)                                                 # its first look at the queue is over
            began = time.monotonic()
            self.sb.job("feedback", self.job_id, stdin="Make the filter sticky.")
            self.assertLess(time.monotonic() - began, 20)                 # it didn't have to wait for `wait`
            self.assertEqual(self.sb.jobjson(self.job_id)["stage"], "implement")
            out, _ = waiting.communicate(timeout=60)
            self.assertIn("resume\t1", out)                               # and `wait` saw the feedback
        finally:
            if waiting.poll() is None:
                waiting.kill()


if __name__ == "__main__":
    unittest.main()
