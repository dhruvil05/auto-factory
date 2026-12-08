"""Where things live. FACTORY_REPO overrides the repo root (tests use it)."""

import os
import re
from pathlib import Path

REPO = Path(os.environ.get("FACTORY_REPO") or Path(__file__).resolve().parents[2]).resolve()
FACTORY = REPO / "factory"
BIN = FACTORY / "bin"
JOBS = FACTORY / "jobs"
WORKTREES = REPO / ".worktrees"
CONFIG_FILE = FACTORY / "config.json"
HISTORY = FACTORY / "config-history"
ARCHIVE = FACTORY / "archive"
PAUSE = FACTORY / "PAUSE"
PREFLIGHT = JOBS / "_preflight"
RUNNER = JOBS / "_runner"
ALERTS = JOBS / "_alerts"  # alert settings (webhook) and recent events: this machine only, never committed


def project_name():
    return re.sub(r"[^a-z0-9]+", "_", REPO.name.lower()).strip("_") or "project"


def posix(path):
    return Path(path).as_posix()


def job_dir(job_id):
    return JOBS / job_id


_git_dir = False


def git_dir():
    """The repository's own .git folder, or None. Agents don't work there, and sandboxed
    tools (Codex) can't write to it."""
    global _git_dir
    if _git_dir is False:
        g, found = REPO / ".git", None
        if g.is_dir():
            found = g
        elif g.is_file():  # a linked worktree or a submodule: ".git" names the real folder
            m = re.match(r"gitdir:\s*(.+)", g.read_text(encoding="utf-8", errors="replace").strip())
            p = Path(m.group(1)) if m else None
            p = p if p is None or p.is_absolute() else REPO / p
            found = p.resolve() if p is not None and p.is_dir() else None
        _git_dir = found
    return _git_dir


def kept_job(job_id):
    """The copy of job.json that job.py keeps for itself (see jobs.load), or None without a .git."""
    g = git_dir()
    return g / "auto-factory" / "jobs" / f"{job_id}.json" if g else None
