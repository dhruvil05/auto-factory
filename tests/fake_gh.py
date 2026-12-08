"""A stand-in for the GitHub CLI, for tests. State lives in $FAKE_GH_STATE (JSON).

Supports only the calls the factory makes. Unknown calls exit 2 so a test
notices when the scripts start using something new.
"""

import json
import os
import re
import subprocess
import sys

import ghstate

STATE = os.environ["FAKE_GH_STATE"]
OPERATOR = "operator"


def load():
    return ghstate.read(STATE)


def save(s):
    ghstate.write(STATE, s)


def opt(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def tick(s):
    s["clock"] = s.get("clock", 0) + 1
    return f"2026-11-12T10:{s['clock'] // 60:02d}:{s['clock'] % 60:02d}Z"


def body_of(args):
    return sys.stdin.read() if opt(args, "--body-file") == "-" else opt(args, "--body", "")


def head_of(pr):
    """The commit the PR's branch is at on the sandbox's origin (beside the state file), or None."""
    origin = os.path.join(os.path.dirname(STATE), "origin.git")
    if not os.path.isdir(origin):
        return None
    res = subprocess.run(["git", "--git-dir", origin, "rev-parse", f"refs/heads/{pr['headRefName']}"],
                         capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else None


def pick(obj, fields):
    return {k: obj.get(k) for k in fields.split(",")} if fields else obj


def main(a):
    s = load()
    s.setdefault("calls", []).append(a)
    out = None
    for what, flag in (("comment", "fail_comment"), ("edit", "fail_label")):  # GitHub failing mid-move
        if a[:2] in (["issue", what], ["pr", what]) and s.get(flag):
            save(s)
            print("HTTP 502: GitHub is having a moment", file=sys.stderr)
            return 1
    if a[:2] == ["api", "user"]:
        out = OPERATOR
    elif a[0] == "api":
        path = next((x for x in a[1:] if x.startswith("repos/")), "").split("?")[0]
        m = re.match(r"repos/\{owner\}/\{repo\}/issues/(\d+)(/comments)?$", path)
        r = re.match(r"repos/\{owner\}/\{repo\}/pulls/(\d+)/reviews(?:/(\d+)/comments)?$", path)
        issue = s["issues"].get(m.group(1)) if m else None
        pr = s.get("prs", {}).get((m or r).group(1)) if (m or r) else None
        if issue is not None:  # GitHub's rendered HTML of an issue or its comments (for signed image links)
            out = ([{"body_html": c.get("body_html", ""), "body": c["body"], "user": {"login": c["author"]["login"]},
                     "created_at": c["createdAt"]} for c in issue["comments"]] if m.group(2)
                   else {"body_html": issue.get("body_html", "")})
        elif m and m.group(2) and pr is not None:  # a PR's conversation comments (tests add them as api_comments)
            out = pr.get("api_comments", [])
        elif r and pr is not None:  # a PR's reviews, or one review's line comments
            reviews = pr.get("reviews", [])
            if r.group(2):
                out = next((rv.get("comments", []) for rv in reviews if str(rv["id"]) == r.group(2)), [])
            else:
                out = [{k: v for k, v in rv.items() if k != "comments"} for rv in reviews]
    elif a[0] == "issue":
        if a[1] == "list":
            label = opt(a, "--label")
            out = [pick(i, opt(a, "--json")) for i in s["issues"].values()
                   if i["state"] == "OPEN" and any(lb["name"] == label for lb in i["labels"])]
        else:
            issue = s["issues"][str(a[2])]
            if a[1] == "view":
                out = pick(issue, opt(a, "--json"))
            elif a[1] == "comment":
                issue["comments"].append({"author": {"login": OPERATOR}, "body": body_of(a), "createdAt": tick(s)})
                out = ""
            elif a[1] == "edit":
                if opt(a, "--add-label"):
                    for name in opt(a, "--add-label").split(","):
                        if name not in [lb["name"] for lb in issue["labels"]]:
                            issue["labels"].append({"name": name})
                if opt(a, "--remove-label"):
                    drop = set(opt(a, "--remove-label").split(","))
                    issue["labels"] = [lb for lb in issue["labels"] if lb["name"] not in drop]
                out = ""
    elif a[0] == "pr":
        prs = s.setdefault("prs", {})
        if a[1] == "list":
            out = [pick(p, opt(a, "--json")) for p in prs.values()
                   if p["headRefName"] == opt(a, "--head") and p["state"] == "OPEN"]
        elif a[1] == "create":
            n = str(100 + len(prs) + 1)
            prs[n] = {"number": int(n), "url": f"https://example.test/pr/{n}", "headRefName": opt(a, "--head"),
                      "state": "OPEN", "isDraft": "--draft" in a, "comments": [], "body": opt(a, "--body", "")}
            out = prs[n]["url"]
        else:
            pr = prs[str(a[2])]
            if a[1] == "view":
                out = pick(pr, opt(a, "--json"))
            elif a[1] == "ready":
                pr["isDraft"] = False
                out = ""
            elif a[1] == "comment":
                pr["comments"].append(body_of(a))
                out = ""
            elif a[1] == "merge":
                if s.get("fail_merge"):
                    save(s)
                    print("merge blocked by branch protection", file=sys.stderr)
                    return 1
                want = opt(a, "--match-head-commit")
                if want and head_of(pr) not in (None, want):  # like GitHub: the branch moved since
                    save(s)
                    print("Head branch was modified. Review and try the merge again.", file=sys.stderr)
                    return 1
                pr["state"] = "MERGED"
                pr["method"] = a[3]
                pr["merged_sha"] = want
                out = ""
            elif a[1] == "close":
                pr["state"] = "CLOSED"
                out = ""
    if out is None:
        save(s)
        print(f"fake gh: unsupported call {a}", file=sys.stderr)
        return 2
    save(s)
    print(out if isinstance(out, str) else json.dumps(out))
    return 0


if __name__ == "__main__":
    with ghstate.locked(STATE):   # one call at a time: each reads the whole state and writes it back
        code = main(sys.argv[1:])
    sys.exit(code)
