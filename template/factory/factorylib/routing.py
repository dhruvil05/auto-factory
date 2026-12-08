"""Reviewers and the auto-merge rule for a job, from intake's risk and areas and config.json.

route.py records the result when intake accepts a job. job.py works it out again before a
merge, so a job never merges on a rule that Settings no longer allow.
"""

from . import config

TIER_UP = {"haiku": "sonnet", "sonnet": "opus", "opus": "opus", "fable": "fable"}


def plan(cfg, intake):
    """(reviewers, auto_merge, reason, always_human) for an intake decision."""
    risk = intake.get("risk")
    if risk not in cfg["routing"]:
        raise ValueError(f"risk {risk!r} isn't low, medium or high")
    reviewers = {"code": cfg["routing"][risk]["code"]}
    for surface in intake.get("surfaces", []):
        if surface not in cfg["surface_reviewers"]:
            raise ValueError(f"area {surface!r} isn't in config.json surface_reviewers")
        reviewers.update(cfg["surface_reviewers"][surface])
    if cfg["routing"][risk].get("light_review") and risk != "high" and "ui" in reviewers:
        reviewers.pop("ux", None)  # light review: the UI reviewer (screens against the issue) covers UI work alone
    human_areas = [s for s in intake.get("surfaces", []) if s in cfg["always_human_surfaces"]]
    no_checks = not config.enabled_checks(cfg)
    if no_checks:
        reviewers = {name: TIER_UP[model] for name, model in reviewers.items()}
    if risk == "high":
        reason = "high risk always goes to a human"
    elif human_areas:
        reason = f"{', '.join(human_areas)} changes always go to a human"
    elif no_checks:
        reason = "this project has no automated checks"
    elif not cfg["routing"][risk]["auto_merge"]:
        reason = f"auto-merge is off for {risk} risk"
    else:
        reason = None
    return reviewers, reason is None, reason, bool(human_areas) or risk == "high" or no_checks
