"""Job files: loading, saving, and the values derived from a job's number."""

import json
from datetime import datetime, timezone

from . import lock, paths
from .files import atomic_write

RUNNING = ("intake", "spec", "implement", "gate", "review", "approve", "merging")
WAITING = ("needs-info", "needs-human")
TERMINAL = ("merged", "rejected")
STAGES = RUNNING + WAITING + TERMINAL
ROLE_OFFSETS = {"implementer": 0, "ux": 1, "ui": 2, "access": 3}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class NoJob(Exception):
    pass


class BrokenJob(NoJob):
    """A job folder whose job.json can't be used. Only that job is out; the others go on."""


TAMPERED = "job.json was changed outside the factory's scripts"
UNREADABLE = "job.json couldn't be read"


def _read(path, job_id=None):
    """The job in `path`, or None when the file is missing, cut short, not JSON, or not a job."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = (isinstance(data, dict) and isinstance(data.get("id"), str) and isinstance(data.get("issue"), int)
          and data.get("stage") in STAGES and isinstance(data.get("started"), str)
          and (job_id is None or data["id"] == job_id))
    return data if ok else None


def load(job_id, locked=True):
    """The job as job.py last saved it.

    job.py keeps its own copy of every job.json under .git/auto-factory/, where agents don't
    work. That copy is the truth: a job.json edited by anything else (an agent told to by an
    issue's text, say) is ignored, and put back the next time a command holds the job's lock.
    The job then needs a person to merge it. A job with no kept copy yet (made by an older
    version) is taken as it is."""
    path = paths.job_dir(job_id) / "job.json"
    if not path.exists():
        raise NoJob(f"no job {job_id}")
    if locked:
        lock.hold(paths.job_dir(job_id) / ".lock")
    kept_file = paths.kept_job(job_id)
    kept = _read(kept_file, job_id) if kept_file else None
    mirror = _read(path, job_id)
    if kept is None:
        if mirror is None:
            raise BrokenJob(f"{job_id}: {UNREADABLE} (damaged, or not a job). Put the file back from a backup, "
                            f"or delete factory/jobs/{job_id} to start the issue again")
        return mirror
    if locked and mirror != kept:  # under the lock no save is half done
        if mirror is None:  # cut short or damaged (a crash, a full disk): nobody gains from that
            note(job_id, f"{UNREADABLE}; it was written again from the factory's own copy")
        else:  # a readable job that job.py didn't write: a foreign edit
            kept["merge_hold"] = kept["auto_merge_reason"] = TAMPERED
            kept["auto_merge"] = False
            note(job_id, f"{TAMPERED}; the change was undone, and this job now waits for you to merge it")
        save(kept)
    return kept


def save(job):
    text = json.dumps(job, indent=2) + "\n"
    kept_file = paths.kept_job(job["id"])
    if kept_file:  # first, so a reader never finds the mirror newer than the copy it is checked against
        atomic_write(kept_file, text, durable=True)
    atomic_write(paths.job_dir(job["id"]) / "job.json", text, durable=True)


def note(job_id, msg):
    """A line in runs/warnings.md, which the job's page shows above its steps."""
    f = paths.job_dir(job_id) / "runs" / "warnings.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as out:
        out.write(f"- {now()} {msg}\n")


def all_jobs(locked=False, broken=None):
    """Every job that can be read. One damaged job.json must not stop the queue, the runner
    or the dashboard: it is left out, and named in `broken` (a list) when the caller gives one."""
    found = []
    for p in sorted(paths.JOBS.iterdir()) if paths.JOBS.exists() else []:
        if not (p.is_dir() and (p / "job.json").exists()):
            continue
        try:
            found.append(load(p.name, locked))
        except BrokenJob as e:
            if broken is not None:
                broken.append({"id": p.name, "error": str(e)})
    return found


def resolve(arg, locked=True):
    if str(arg).isdigit():
        matches = [j for j in all_jobs() if j["issue"] == int(arg)]
        if not matches:
            raise NoJob(f"no job for issue #{arg}")
        return load(matches[-1]["id"], locked)
    return load(arg, locked)


def number(job):
    return int(job["id"].split("-", 1)[0])


def port_for(cfg, job, role="implementer"):
    role = role.removeprefix("reviewer-")
    if role not in ROLE_OFFSETS:
        raise ValueError(f"role must be one of {', '.join(ROLE_OFFSETS)}")
    return cfg["ports"]["base"] + cfg["ports"]["step"] * number(job) + ROLE_OFFSETS[role]


def db_name(cfg, job):
    pattern = cfg["env"]["db_name"]
    if not pattern:
        return None
    return pattern.replace("{project}", paths.project_name()).replace("{n}", str(number(job)))


def values(cfg, job, role="implementer", worktree=None):
    """Placeholder values for commands, and the matching environment variables."""
    v = {
        "JOB": job["id"],
        "N": str(number(job)),
        "PORT": str(port_for(cfg, job, role)),
        "DB": job.get("db") or db_name(cfg, job) or "",
        "WORKTREE": paths.posix(worktree or job["worktree"]),
    }
    env = {f"FACTORY_{k}": val for k, val in v.items()}
    return v, env


def expand(command, v):
    for k, val in v.items():
        command = command.replace("{" + k + "}", val)
    return command


def header_line(cfg, job):
    folder = paths.posix(paths.job_dir(job["id"]))
    return (f"Job: {job['id']}. Job folder: {folder}/. Main checkout: {paths.posix(paths.REPO)}. "
            f"Worktree: {paths.posix(job['worktree'])}. Branch: {job['branch']}. "
            f"Base: origin/{cfg['base_branch']}. Issue: #{job['issue']}. "
            f"Port: {port_for(cfg, job)}. DB: {job.get('db') or 'none'}.")
