"""Turn intake's risk and areas into the job's reviewers and its auto-merge rule.

Usage: python factory/bin/route.py <job>

Reads risk and surfaces from intake.md, looks them up in config.json
(`routing`, `surface_reviewers`, `always_human_surfaces`) and records the result
with `job.py agents`. Prints the reviewer set.
"""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from factorylib import config, jobs, paths  # noqa: E402
from factorylib.routing import TIER_UP, plan  # noqa: E402,F401

def die(msg):
    print(f"route: {msg}", file=sys.stderr)
    sys.exit(1)


def main(argv):
    if len(argv) != 1:
        die("usage: route.py <job>")
    cfg = config.load()
    job_py = str(paths.BIN / "job.py")
    res = subprocess.run([sys.executable, job_py, "sync", argv[0]], capture_output=True, text=True)
    if res.returncode != 0:
        die(res.stderr.strip())
    job = jobs.resolve(argv[0], locked=False)
    if not job.get("intake"):
        die(f"{job['id']} has no intake.md")
    try:
        reviewers, auto_merge, reason, always_human = plan(cfg, job["intake"])
    except ValueError as e:
        die(str(e))
    spec = json.dumps({"reviewers": reviewers, "auto_merge": auto_merge, "reason": reason,
                       "always_human": always_human})
    res = subprocess.run([sys.executable, job_py, "agents", job["id"], spec], capture_output=True, text=True)
    if res.returncode != 0:
        die(res.stderr.strip())
    print(f"{job['id']}: reviewers " + ", ".join(f"{k} {v}" for k, v in reviewers.items())
          + f"; auto-merge {'on' if auto_merge else 'off (' + reason + ')'}")


if __name__ == "__main__":
    main(sys.argv[1:])
