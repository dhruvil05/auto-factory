# auto-factory contracts

The fixed interfaces between the scripts, the agents, the orchestrator skill and
the dashboard. Change one side only together with the other.

Paths below are relative to the **target repo** the factory is installed in
(the "main checkout", `<repo>`). In this package they live under `template/`.

```
<repo>/.claude/skills/factory/SKILL.md      orchestrator (/factory)
<repo>/.claude/agents/<name>.md             one file per agent
<repo>/factory/config.json                  settings (edited from the dashboard)
<repo>/factory/bin/job.py                   the only writer of job.json
<repo>/factory/bin/gate.py                  checks + built-in rules → round-N/checks.md
<repo>/factory/bin/route.py                 risk + surfaces → reviewers, auto_merge
<repo>/factory/bin/env.py                   per-job .env, database, seed
<repo>/factory/bin/port.py                  ports: which, free, kill
<repo>/factory/bin/shot.py                  signed-in screenshots (optional Playwright)
<repo>/factory/bin/serve.py                 dashboard + settings server (127.0.0.1)
<repo>/factory/bin/run.py                   tool-neutral runner: drives any agent CLI (Claude, Codex, DeepSeek…)
<repo>/factory/bin/put.py                   writes files / applies apply_patch-style patches from stdin, for agent tools without an editor
<repo>/factory/factorylib/                  shared Python (stdlib only)
<repo>/factory/dashboard/index.html         dashboard single-page app
<repo>/factory/seed-users.json              test-only users per role (optional)
<repo>/factory/jobs/<job-id>/               runtime state (gitignored)
<repo>/factory/jobs/<job-id>/attachments/   images from the issue (image-<k>.<ext>), for the agents
<repo>/factory/jobs/_runner/                the runner's lock, state.json, STOP request, runner.log
<repo>/factory/jobs/_alerts/                settings.json (webhook, events; this machine only) and events.jsonl
<repo>/factory/config-history/              previous settings (gitignored)
<repo>/.worktrees/<job-id>/                 each job's worktree (gitignored)
```

Every script is run as `python factory/bin/<name>.py …` from `<repo>` (never by
shebang). Python 3.10+, standard library only. Scripts print one line on
success, an error line starting with `<script>: ` on stderr and a non-zero exit
on refusal.

## Stages

```
intake → needs-info | rejected | spec
needs-info → intake | rejected
spec → implement
implement → gate | needs-human
gate → review | implement | needs-human
review → approve | implement | needs-human
approve → merging | needs-human
merging → needs-human
needs-human → implement | rejected
any unfinished stage → merged   (when its PR is merged on GitHub)
```

Running stages (hold a concurrency slot): `intake, spec, implement, gate,
review, approve, merging`. Waiting: `needs-info, needs-human`. Terminal:
`merged, rejected`.

## Job id, branch, ports, database

- Job id: `NNN-slug` (`045-add-a-priority-column`), NNN = next free number,
  slug = first 4 words of the issue title.
- Branch `factory/<job-id>`, worktree `.worktrees/<job-id>`.
- Ports: `n` = NNN as an integer. `base + step*n + offset` where offset is
  implementer 0, reviewer-ux 1, reviewer-ui 2, reviewer-access 3.
  `python factory/bin/port.py for <job> <role>` prints it.
- Database name: `config.env.db_name` with `{project}` and `{n}` replaced
  (default `{project}_job_{n}`); `project` = repo folder name, lowercased,
  non-alphanumerics → `_`.

## The header line

Every agent prompt starts with the line `python factory/bin/job.py header <job>`
prints:

```
Job: <id>. Job folder: <repo>/factory/jobs/<id>/. Main checkout: <repo>. Worktree: <repo>/.worktrees/<id>. Branch: factory/<id>. Base: origin/<base>. Issue: #<n>. Port: <implementer port>. DB: <db name or none>.
```

Paths use forward slashes. `Job: <id>.` must stay first: cost attribution and
the implementer's Stop hook find the job by it.

## Agent files (one file per agent; first line is machine-read)

| Agent | Writes | First line(s) | Replies with |
|---|---|---|---|
| intake | `intake.md` | `DECISION: ACCEPT\|NEEDS-INFO\|REJECT`, `RISK: low\|medium\|high`, `SURFACES: <list>\|none`, `RESCOPED: yes\|no`, blank line | the DECISION line |
| spec-writer | `spec.md` | `# <title>` then `> Issue #<n>: <issue title>` | `SPEC: <title>` |
| implementer | `impl.md` | `STATUS: READY\|BLOCKED` | that line |
| reviewer-`<r>` | `round-<N>/review-<r>.md` | `VERDICT: PASS\|CHANGES` | that line |
| approver | `decision.md` | `APPROVE\|ESCALATE` | that line |

`SURFACES` is a comma-separated subset of `ui, security, data, access,
integration`, or `none`. Reviewers `<r>`: `code, security, ux, ui, data, access`.

Every agent file has a `## Summary` of at most 3 bullets right after its header; the
dashboard shows it. Sections per file:

- intake.md: Summary, Scope, Why, Questions (NEEDS-INFO only). Everything below
  the header is posted on the issue.
- spec.md: Summary, Context, Requirements, Acceptance criteria, Role matrix
  (when `ui` or `access`), Out of scope, Assumptions.
- impl.md: Summary, Changes, Acceptance criteria, Validation, Log (`### Round N`
  entries), Blocked (BLOCKED only).
- review-*.md: Summary, Findings (`None.` when empty), Notes.
- decision.md: Summary, Why, Acceptance criteria, For the human (ESCALATE).
  Everything below the first line is posted on the PR when the job goes to a human.

Files written by scripts: `job.json`, `issue.md` (quoted, data only),
`round-<N>/checks.md` + `checks.log`, `round-<N>/merge-checks.md` +
`merge-checks.log`, `feedback-<k>.md`, `rejection.md`, `intake-<k>.md`
(previous intake after a NEEDS-INFO reply), `round-<N>/shots/*.png`.

## checks.md (gate output)

```
GATE: PASS|FAIL
COMMIT: <sha>

## Summary
- …

## Steps
| Step | Result | Time |
|---|---|---|
| lint | PASS | 8s |
| tests | PASS (FLAKY: passed on retry) | 1m 39s |

## Built-in rules
| Rule | Result |
|---|---|
| protected paths | PASS: none changed |
| diff budget | PASS: 214 lines, 7 files (high: 1500, 40) |
| secret scan | PASS: clean |
| local-only env | PASS |

## Failure
Last 80 lines of <step>: ```…```
```

## job.json

```json
{
  "id": "045-add-a-priority-column", "issue": 45, "title": "…", "issue_url": "…",
  "pr": 58, "pr_url": "…", "branch": "factory/045-…", "worktree": "<abs path>",
  "stage": "needs-human", "round": 1, "round_limit": 3,
  "intake": {"decision": "ACCEPT", "risk": "high", "surfaces": ["data"], "rescoped": false},
  "agents": {"reviewers": {"code": "sonnet", "data": "opus"}},
  "auto_merge": false, "auto_merge_reason": "data changes always go to a human",
  "always_human": true, "held": true, "merge_hold": null,
  "gate": "PASS", "reviews": {"code": "PASS", "data": "PASS"},
  "port": 5550, "db": "backoffice_app_job_45",
  "cost": {"usd": 1.38, "by_agent": {"intake": 0.21}, "partial": false, "tokens": {…}, "agents": {…}},
  "started": "2026-11-12T10:00:00Z", "ended": null,
  "paused": null,
  "history": [{"at": "…", "from": "intake", "to": "spec"}]
}
```

`held: true` = the approver said APPROVE but auto-merge is off for this job, so
it waits for a human merge. `cost.partial` = some model had no price in config.
`run_now` (a time, absent until `job.py run-now`) = this job's runs don't wait
for cheaper hours.

**job.py's own copy.** Every save also writes
`<repo>/.git/auto-factory/jobs/<job-id>.json`, and every load reads that copy,
not the one in the job folder. Agents don't work under `.git`, and sandboxed
tools can't write there. When a command that holds the job's lock finds the
job folder's `job.json` different from the copy, it puts the copy back, sets
`merge_hold` (so `auto_merge` is false) and adds a line to `runs/warnings.md`.
A job with no copy yet (made by an older version) is read as it is and gets
one on its next save.

**A damaged job.json.** Both copies are written through a temporary file and
flushed to the disk before they replace the old ones. If the job folder's
`job.json` can't be read (cut short, empty, not a job) and the copy can, the
file is written again from the copy with a line in `runs/warnings.md`;
nothing is held. If neither can be read, every command on that job fails with
`<job>: job.json couldn't be read …`, and the job is left out everywhere
else: `jobs.all_jobs` skips it, the queue, the runner and the dashboard go on
with the other jobs, and `/api/state` names it in `broken_jobs`. While a job
is in that state, `queue` holds new issues and `create` refuses, because the
damaged job could belong to any issue.

**Moves can be repeated.** A stage change is saved only when all of it
worked, so one that failed halfway is made again from the same stage. To make
that safe, the comment that goes with a move is posted once: `posted` in
`job.json` holds `<history length>:<hash of the comment>` for the move being
made, saved as soon as the comment is out. Labels and the PR's draft state
are set to the same result when repeated. Starting the spec (worktree, `.env`,
database, comment) is all or nothing: when any part fails, the database is
dropped (`env.db_drop`) and the worktree removed, so the next try starts
clean.

`merge_hold` is the reason a job may no longer merge on its own: a `job.json`
edited outside the scripts, or an agent that changed job files it doesn't own
(`job.py hold-merge`). Routing doesn't lift it.

`intake` is read from `intake.md` only while the stage is `intake`. After
that it stays as routed: it sets the reviewers, the diff budget and
auto-merge, so a later edit of `intake.md` changes nothing.
`paused: {"at": "<iso>", "now": bool}` = a person paused this one job (`now`:
its running agent is ended at once); null otherwise. A paused job holds no
slot, the queue shows it as `hold … paused`, and no orchestrator moves it.

## Images in the issue

`write_issue_md` (on `create` and when intake runs again) downloads every
image in the issue body and in trusted comments into `attachments/`
(`image-1.png`, …) and points `issue.md` at them: inside the quoted text an
image becomes `[image (alt): attachments/image-1.png]`, or
`[image: <url> — couldn't download: <why>]`. A `## Images` section at the end
lists the saved files by absolute path. Rules: GitHub-hosted links only
(`github.com`, `*.githubusercontent.com`, plus hosts in
`$FACTORY_IMAGE_HOSTS`); private-repo images through the signed links in
GitHub's rendered HTML (`gh api … Accept: application/vnd.github.full+json`),
else the link with `gh auth token` sent to github.com only; at most 20
images, 10 MB each; PNG, JPEG, GIF and WebP only (checked by content). A
failed download never stops the job.

## job.py commands

```
queue                    rows: action issue job stage note (action: resume|new|hold|wait|skip)
create <issue>           new job; prints the id
header <job>             the prompt header line
advance <job> <stage>    move or refuse
merge <job>              APPROVE → (held if auto-merge off) | sync base, gate --merge, gh pr merge --match-head-commit
feedback <job>           stdin → feedback-<k>.md; needs-human → implement
reject <job>             stdin → rejection.md; needs-info|needs-human → rejected
agents <job> <json>      used by route.py only
hold-merge <job> <why>   set merge_hold: the job waits for a person to merge it (used by run.py)
reprice [<job>…]         estimate finished runs again with today's prices (all jobs when none is named)
sync <job>               refresh gate, reviews, cost from files
summary [<job>…]         table
preflight                run the gate on origin/<base> in a scratch worktree
pause | unpause          create/remove factory/PAUSE
pause <job> [--now]      set job.json paused (with --now the runner ends its running agent)
unpause <job> | retry <job>   clear paused and runs/stopped.md: a runner picks the job up again
run-now <job>            set run_now: the runner no longer holds this job's runs for cheaper hours (runner.off_peak)
wait [--timeout <s>]     block until queue has new/resume rows (prints them) or exit 3 (default 540 s); holds no job lock while it sleeps
archive <job>            zip a terminal job into factory/archive/
```

`<job>` is a job id or an issue number.

**merge.** Three checks stand between APPROVE and the merge:

1. Auto-merge must be on in `job.json` and still be allowed by today's
   settings (`routing.plan` is run again). If not, the job is held for a
   person.
2. The worktree's HEAD must be the `COMMIT` of this round's passing
   `checks.md`. A commit made after the gate sends the job to needs-human.
3. After syncing with the base branch, `merge-checks.md` must say `GATE: PASS`
   for the new HEAD, and `gh pr merge` gets `--match-head-commit <that sha>`,
   so GitHub refuses if the PR's head is anything else.

**Cost caps.** `cost_caps_usd.job`: a job at or over the cap may only move to
needs-human. A job with tokens that have no price (`cost.unpriced`) is refused
with `cost cap $N can't be checked: no price for <models>` until the price is
set or the cap removed; it stays in its stage. `run.py` also checks the cap
every few seconds while an agent works (for tools whose usage can be read
while they run, such as Codex), ends the agent when the job reaches it, and
moves the job to needs-human. `cost_caps_usd.run`: `queue` holds new and
answered jobs once agent runs started in the last 24 hours add up to the cap
(the /factory skill's agents count by their job's start), or when one of
those runs has tokens without a price.

## config.json (validated by factorylib/config.py; the dashboard edits it)

```json
{
  "version": 1,
  "base_branch": "main",
  "merge_method": "squash",
  "shell": "system",
  "concurrency": 1,
  "max_rounds": 3,
  "labels": {"queue": "factory", "needs_info": "factory:needs-info", "needs_human": "factory:needs-human"},
  "models": {"intake": "fable", "spec-writer": "opus", "implementer": "opus", "approver": "opus"},
  "routing": {
    "low":    {"code": "haiku",  "auto_merge": false, "light_review": false},
    "medium": {"code": "sonnet", "auto_merge": false, "light_review": false},
    "high":   {"code": "sonnet", "auto_merge": false, "light_review": false}
  },
  "surface_reviewers": {
    "ui": {"ux": "sonnet", "ui": "haiku"},
    "security": {"security": "opus"},
    "data": {"data": "opus"},
    "access": {"access": "opus"},
    "integration": {"security": "opus"}
  },
  "always_human_surfaces": ["data", "access", "integration"],
  "checks": [
    {"name": "tests", "cmd": "…", "enabled": true, "timeout": 900, "retry_on_fail": 1}
  ],
  "checks_none_ok": false,
  "env": {
    "template": ".env.factory",
    "db_name": "{project}_job_{n}",
    "db_create": "", "db_drop": "", "migrate": "", "seed": "",
    "dev_server": "",
    "login_path": "",
    "local_hosts": ["localhost", "127.0.0.1", "::1"]
  },
  "ports": {"base": 5100, "step": 10},
  "protected_paths": ["factory/*", ".claude/*", ".github/workflows/*"],
  "diff_budget": {
    "low": {"lines": 300, "files": 10},
    "medium": {"lines": 800, "files": 25},
    "high": {"lines": 1500, "files": 40}
  },
  "cost_caps_usd": {"job": null, "run": null},
  "prices_usd_per_mtok": {}
}
```

- `shell`: `system` (cmd.exe on Windows, sh elsewhere), `bash`, or `powershell`.
- Commands in `checks` and `env` may use `{JOB}`, `{N}`, `{PORT}`, `{DB}`,
  `{WORKTREE}`; they also get env vars `FACTORY_JOB`, `FACTORY_N`,
  `FACTORY_PORT`, `FACTORY_DB`, `FACTORY_WORKTREE`.
- `login_path`: optional dev-only login URL template, e.g. `/dev-login?as={ROLE}`.
  When empty, `shot.py` signs in with `factory/seed-users.json`.
- `prices_usd_per_mtok`: `{"<model id>": {"input", "output", "cache_read"?,
  "cache_write_5m"?, "cache_write_1h"?, "source"?, "updated"?, "schedule"?}}`,
  USD per million tokens. `input` and `output` are required; a cache price left
  out costs the same as input. The model id is the one the tool really used
  (shown on the job page), matched exactly or as a prefix. Edited in Settings,
  General, Prices. A model without a price shows its tokens but no cost.
  - `source`: `openrouter:<id>` or `litellm:<id>`, the list entry it came from.
  - `updated`: `YYYY-MM-DD`.
  - `schedule`: `[{"days": ["mon", …], "from": "01:00", "to": "04:00", "input"?,
    "output"?, "cache_read"?}]`, in UTC. `to` may be `24:00`, and a window may
    wrap past midnight. The first window that holds a time gives the price, and
    fields it leaves out keep the base price.
  - `factorylib/prices.py` reads the lists (OpenRouter
    `https://openrouter.ai/api/v1/models`, LiteLLM
    `model_prices_and_context_window.json`) only when asked, and keeps them a
    day in `factory/jobs/_prices/`.
- Locked: `factory/*` and `.claude/*` can't be removed from `protected_paths`.

## Project profile (makes the agents fit any project)

The agent instructions are domain-neutral. Everything specific to one project
lives in a **Factory profile**: a `## Factory profile` section in the
project's `AGENTS.md` (Codex loads it automatically; `CLAUDE.md` imports it
with a line `@AGENTS.md`, so Claude Code loads it too). `install.py --profile
<name>` seeds it from `profiles/<name>.md`; you then replace the bracketed parts.
Its subsections, by these exact names:

| Subsection | Holds | Used by |
|---|---|---|
| `### What this project is` | product in 1–3 lines, who uses it | intake, spec-writer, approver |
| `### Users and roles` | roles and what each may do, or `None` | spec-writer, ux, access |
| `### Sensitive areas` | what always goes to a human (money, data deletion, …) | intake, approver |
| `### Authorization` | where access checks live (middleware, policies), how to verify | implementer, access, security |
| `### Data rules` | scoping/tenancy, audit log, migration tool and rules, money/rounding, or `None` | implementer, data, spec-writer |
| `### UI conventions` | design system, components, theme location, or `No UI` | implementer, ui, ux |
| `### Verify` | how to see the change working (dev server, seeded users) | implementer, ux, ui |
| `### Terms` | glossary (optional) | everyone |

A subsection that is missing, `None` or `No UI` turns the matching checks off.
Agents never assume a domain the profile doesn't state.

## Working rules every agent follows (token budget)

Each agent file carries the same short "Working rules" block:

- Context is the job header, the inputs listed for the role, and the project
  profile. Don't explore beyond what the task needs.
- Search before reading (grep/glob for symbols and paths). Read around the
  relevant lines; read a whole file only when it is short or you change or
  review all of it. Never read generated, vendored, minified, lock or build
  files, and never dump large files.
- Stop reading as soon as you can do the task.
- Write short: `## Summary` is at most 3 bullets; don't restate the spec or
  the diff; Findings are only real problems.

Reviewers: **Findings** are blocking (they make the verdict CHANGES); **Notes**
never block. Reviewers whose area the diff doesn't touch write a short PASS
straight away (e.g. no UI files changed → `reviewer-ui` passes).

## Re-reviews only look at what changed

From round 2, the task line of a reviewer may end with
`Previous review: round <M> at <sha>.` It comes from
`python factory/bin/job.py reviewed <job> <reviewer>`, which prints
`round-<M> <sha>` (the latest earlier round with that reviewer's file, and the
commit its gate passed) or `none`. With it, the reviewer reads its own
`round-<M>/review-<r>.md`, checks each earlier finding, and reviews only
`git diff <sha>..HEAD` for new problems. Without it, it reviews the whole
branch (`git diff origin/<base>...HEAD`).

## Prompt layout for other agent tools

`run.py` sends the role's instructions **first** and the job-specific block
**last** (`## This job`: header line, `Role:`, task line, optional port), so
the unchanging part can be cached by the provider.

After the job block comes `## Job files`: a `### <name>` heading and a fenced
copy, as of the run's start, of each job file the role reads. The fence is
longer than any backtick run in the file.

| Role | Files copied in |
|---|---|
| intake | issue.md |
| spec-writer | issue.md, intake.md |
| implementer | spec.md, impl.md; then what the round answers: `feedback-K.md`, decision.md and merge-checks.md after feedback, the last round's checks.md after a gate failure, or the last round's `review-*.md` whose first line is `VERDICT: CHANGES` |
| reviewer-* | spec.md, impl.md, the round's checks.md, and its own review of the round before |
| approver | intake.md, spec.md, impl.md, every `feedback-K.md`, the round's checks.md and `review-*.md` |

A file that doesn't exist yet is left out. issue.md is labelled as quoted data
from the issue's author. A file over 20,000 characters is not copied; its
heading says to read it from the job folder.

Two more blocks follow the files, so agents don't run commands to get them:

- `### Settings` (implementer only): `protected_paths`, the check steps, the
  diff budget for the job's risk and `env.migrate`, from config.json.
- `### The change` (reviewers and the approver): the range (`origin/<base>...HEAD`,
  or `<sha>..HEAD` for a reviewer that reviewed an earlier round), HEAD's sha,
  `git diff --stat` and the diff. Over 30,000 characters, the diff is cut to
  the files that fit (none over 12,000) and the rest are named under "Left
  out, too long to copy". The block is left out when the worktree or the
  range can't be read.

The preamble names `put.py`
(`python <repo>/factory/bin/put.py write <file>` or `… patch`, text on stdin)
for tools without a working file editor. When the agent's shell is Windows
PowerShell it adds that shell's rules (`;` in place of `&&`, quoting, no bash
commands). The shell is the harness key `shell`: `powershell`, `bash`, or
`auto` (default): bash except on Windows, where only a `claude` command gets
bash. When `rg` isn't on PATH, the runner puts the newest ripgrep from
Codex's install folder in front of the agent's PATH.

`routing.<risk>.light_review` (low and medium only): route.py drops the `ux`
reviewer when the `ui` reviewer is also on the job. Every other reviewer stays.

## Two ways to run the agents

1. **Inside Claude Code**: `/factory run` (the skill) spawns the agents as
   Claude Code subagents.
2. **Any agent CLI**: `python factory/bin/run.py [<issue>] [--watch]` is a script
   orchestrator (also `stop [--now]`, `status`, `doctor`). It starts each agent
   as its own command from config `runner`, checks the file the agent had to
   write, and moves the job on with the same scripts. The state machine and
   files are identical, so a job can switch between the two between runs.

Only one orchestrator works on a project at a time: run.py holds the lock
`factory/jobs/_runner/.lock`, and the skill checks `run.py status` first.

**Watch mode** (`--watch`; the dashboard's Start runs this): the runner keeps
going until stopped. Each job runs in its own thread; one job waiting,
pausing or stopping never holds up the others. It re-reads the queue within
seconds of a person acting on this machine (feedback, reject, pause, resume,
retry, settings) and every `runner.poll_seconds` for GitHub (answers to
intake questions, merges, new issues). A stopped job stays stopped until
`retry` (or `unpause`) removes its `runs/stopped.md`. Without `--watch` it
ends when nothing can move without a person, as before; with `<issue>
--watch` it ends when that issue is merged or rejected.

**Stopping.** `factory/jobs/_runner/STOP` holds `graceful` (start no new step;
finish the ones running) or `now` (also end running agents). A job paused
with `--now` has its agent ended within a second (the process tree is
killed); the run record says `"stopped": true` and the step runs again on
resume. `state.json`: `{pid, beat, started, watch, issue, phase, active,
stopped, exit}`, rewritten every few seconds.

Runner config (inside config.json):

```json
"runner": {
  "harness": "claude",                 // tool for every role…
  "role_harness": {"intake": "codex"}, // …unless a role names its own
  "agent_timeout_minutes": 60,
  "poll_seconds": 60,
  "off_peak": {"wait": false, "max_hours": 4},  // hold a run for cheaper hours, at most this long (1–24)
  "harnesses": {
    "<name>": {
      "cmd": "…",                // one line; placeholders below
      "prompt": "stdin|file",    // how the prompt reaches the tool
      "output": "text|claude-json",
      "model_flag": "--model {MODEL}",
      "models": {"opus": "<model id>"},  // tier → model; missing = tool default
      "shell": "auto|powershell|bash",   // the shell the tool gives its agent; default auto
      "verified": false          // true once the command was checked against the tool's --help
    }
  }
}
```

Placeholders: `{MODEL_FLAG}` (the model flag, or nothing when the tier has no
model), `{MODEL}`, `{TOOLS}` (the role's tools from its agent file, comma
separated), `{PROMPT_FILE}`, `{ROLE}`. Agent commands run from `<repo>` with
the same `FACTORY_*` env vars as checks, plus `FACTORY_ROLE`.

The prompt is `<header line>`, `Role: <role>.`, the task line (e.g.
`Implement round 2. The gate failed: …`, `Review round 1.`), optionally
`Your port: <p>.`, then a tool-neutral preamble and the agent file's body
without frontmatter. A role with a port also gets the dev-server lines: the
exact `env.py serve`/`stop` and `shot.py` commands, or that no `env.dev_server`
is set (skip every server and screenshot step), or that Playwright isn't
installed (no `shot.py`). The runner, not the agent, guarantees: a commit of what
the implementer left uncommitted (sandboxed tools such as Codex can't write
`.git`; `.env` is never included; a BLOCKED whose only reason is git access
gets the commit plus one more implementer turn to re-check its status instead
of going to a human), the gate's dry run
after the implementer (one retry), push + draft PR when the agent couldn't,
one retry when an agent didn't leave its file, reverting code changes by
read-only roles, putting back job files an agent doesn't own, and stopping
when anything touches the main checkout.

**Job files an agent owns.** intake: `intake.md`. spec-writer: `spec.md`.
implementer: `impl.md`. approver: `decision.md`. A reviewer: the round's
`review-<name>.md` files (reviewers run side by side). The runner compares
every `*.md` in the job folder and in `round-*/` before and after each agent.
Any other file that was changed, added or removed is put back, a line goes to
`runs/warnings.md`, and `job.py hold-merge` makes the job wait for a person.

Runner files in the job folder: `runs/NNN-<role>.prompt.md`, `.log`,
`.json` (`{role, harness, model, task, started, seconds, exit, timed_out,
stopped, capped, cost_usd, est_usd, priced_with, tokens, usage, reply, error,
log}`), `runs/warnings.md`, `runs/stopped.md`. `capped` is the job's spend
when the runner ended the agent at the cost cap, else null.

**Cheaper hours** (`runner.off_peak.wait`). Before an agent starts, the runner
looks up the price of the model the run will use: the harness's model for the
tier, else the model that harness last reported for it
(`factory/jobs/_runner/models.json`, `{"<harness>:<tier>": "<model>"}`). When
that price has a `schedule` and a time within `max_hours` is at least 5%
cheaper than now for a typical run, the run waits for the earliest such time.
While it waits, `runs/<role>.waiting` (`{role, model, saving, until, beat}`)
is rewritten every few seconds and removed when the wait ends; one not
rewritten for 30 seconds is ignored. The wait ends early when `job.json` has
`run_now` (set by `job.py run-now`, kept for the rest of the job), the setting
is turned off, the job is paused, or the runner is told to stop.

`usage` is `{input, cached, cache_write, output, model}` or null, and `tokens`
is `input + output` when it is known:

- `input` counts all input tokens, cached ones included. `model` is the model
  the tool really used.
- **Claude Code:** comes from the `usage` block of its JSON result.
- **Codex:** comes from its session file,
  `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-*-<session id>.jsonl` (default
  `~/.codex`), via the last `token_count` event. Codex's own "tokens used" line
  leaves out cached input.
- The harness key `usage` (`auto`, `codex` or `none`) says whether to read Codex
  sessions; `auto` reads them when the command runs `codex`.
- Records written before this field existed are filled in once from the session
  their log names.

While an agent runs, `runs/NNN-<role>.live` (`{role, harness, model, started,
usage, beat}`) is rewritten every 5 seconds. For Codex it carries the session's
running totals, found by its start time and the job and role in its task. It
is deleted when the run ends. A file not rewritten for 30 seconds is ignored.
The run also has `"log": "runs/NNN-<role>.log"`. The log starts as
`$ <command>` and a blank line, gets the agent's output appended as it comes,
and is rewritten whole when the run ends.

## Alerts

`factorylib/alerts.py` appends one JSON line per event to
`factory/jobs/_alerts/events.jsonl`:

```json
{"id": 1795247000000000000, "at": "…", "event": "waiting", "job": "001-x",
 "title": "#7 Status filter", "detail": "needs you: …", "text": "#7 Status filter: needs you: …",
 "url": "<PR or issue URL>"}
```

The events and when they happen:

| Event | When |
|---|---|
| `waiting` | `job.py` moves a job to needs-human |
| `question` | → needs-info |
| `merged` | → merged |
| `rejected` | → rejected |
| `stopped` | `run.py` writes `runs/stopped.md` |
| `webhook-failed` | a webhook post failed; logged only |

The newest 200 are kept.

When `settings.json` has a `webhook` and the event is in `events` (default:
waiting, question, stopped, merged), it is POSTed as
`{"text", "content", "event", "job", "url"}` with a 5-second timeout.

- The address must be `https://`, or `http://` to localhost.
- An alert never raises.
- `FACTORY_NO_WEBHOOK=1` turns posting off.

## Feedback on the PR

`job.py queue` checks each needs-human job's PR for comments and submitted
reviews that start with `/factory`. Only these count:

- written by `gh`'s logged-in account (the operator);
- created after the job's `ended` (when it started waiting) and after
  `pr_feedback_upto` in job.json (the newest comment already taken), so
  nothing is taken twice.

Review line comments are added as ``- `path` line N: comment``.
`/factory reject <why>` runs `job.py reject`. Anything else runs
`job.py feedback` with the texts in time order, then replies "got your
feedback" on the PR. The row is `resume … implement feedback on the PR`.
The needs-human comment on the PR explains this.

Job cost (`job.json` `cost`, recomputed by `serve.py` on each refresh):

```json
{"usd": 0.41, "exact_usd": 0.412, "partial": false, "by_agent": {"implementer": 0.16},
 "tokens": {"input": 8164965, "cached": 8001792, "output": 102497, "total": 8267462},
 "agents": {"implementer": {"runs": 1, "tokens": 3656571, "input": 3622704, "cached": 3583872,
            "output": 33867, "usd": 0.1608, "priced": true, "model": "deepseek-flash", "exact": true}},
 "live": [{"role": "reviewer-ui", "started": "…", "tokens": 412000, "usd": 0.02, "model": "deepseek-flash"}],
 "unpriced": []}
```

- A price row covers the model with exactly its name, or a name that only
  adds a date or version stamp (`-20261101`, `@2026-11-01`, `-latest`, `-v2`);
  the longest row name wins. `gpt-5` doesn't price `gpt-5-mini`: that model
  shows under `unpriced` until it has its own row.
- A run's cost is `cost_usd` when the tool reports one (Claude Code's JSON, or
  the harness's `cost_pattern`: a regex whose one group is the USD amount; the
  last match counts). Otherwise it is estimated from `usage` and the model's
  price.
- The estimate is made once, when the run finishes, and kept in the record as
  `est_usd` with `priced_with` (`{input, output, …, model, on: <date>,
  by_hour}`). Later price changes leave it alone; `job.py reprice` (the
  dashboard's **Reprice past jobs**) works it out again. A record without
  `est_usd` (an older one, or a model that had no price then) is estimated
  from today's prices each time.
- An estimate uses the record's `usage_by_time` when present: Codex turns'
  tokens by 15-minute UTC slot (`{"2026-12-01T13:15": {input, cached,
  cache_write, output}}`), each slot priced at the price in force then.
  Otherwise the whole run is priced at its start time; a live run at the
  current time. Older records get `usage_by_time` once, from their session.
- `reported_usd` and `estimated_usd` split `exact_usd`; each agent has
  `reported`, `estimated` and `source` (`reported`, `estimated` or `mixed`).
- `partial` means a finished run has neither.
- `exact: false` means some runs only had a token count that leaves out cached
  input.

## Dashboard API (`serve.py`, 127.0.0.1 only)

Every `/api/` request needs header `X-Factory-Token: <token>` (printed by
`serve.py` and given to the page as `#token=<token>` in the URL) and a `Host`
of `127.0.0.1:<port>` or `localhost:<port>`. JSON in, JSON out.

```
GET  /                              dashboard/index.html
GET  /api/state                     {project, paused, config, config_errors: [text], config_dirty, jobs: [job.json + stopped + waiting], broken_jobs: [{id, error}], slots: {used, total}, preflight, runner, server_outdated, alerts: [last 30 events]}
GET  /api/jobs/<id>                 {job, files: [{path, first_line, summary: [..], size}], working: [{role, harness, model, started, log, log_size, tokens, tail}], waiting}
GET  /api/jobs/<id>/file?path=<p>   {path, content}, or the bytes for .png/.jpg/.gif/.webp (path must stay inside the job folder)
POST /api/config                    {config} → 200 {config} | 400 {errors: [..]} | 409 {error} (a job is in gate/merging)
GET  /api/config/history            {entries: [{name, at}]}
GET  /api/config/diff               {diff}   (git diff of factory/config.json)
POST /api/pause                     {paused: bool} → {paused}
POST /api/preflight                 202 {status: "running"}
GET  /api/preflight                 {status: idle|running|done, result: {gate, commit, at, steps: [{name, result, seconds}], rules: [{name, result}]}|null}
POST /api/jobs/<id>/feedback        {text} → {job}
POST /api/jobs/<id>/reject          {text} → {job}
POST /api/jobs/<id>/control         {action: pause|stop|resume|retry|run-now} → {job, message} | 409 {error}
GET  /api/runner                    {runner, log}   (log: the last 200 lines of runner.log)
POST /api/runner                    {action: start|stop|stop-now} → {runner, message} | 409 {error}
GET  /api/alerts                    {webhook_set, webhook_hint, events, event_names}   (never the full webhook)
POST /api/alerts                    {events, webhook?} → the same | 400 {error}   (no webhook: keep it; "": remove it)
POST /api/alerts/test               {} → {ok} | 409 (no webhook) | 502 {error}
GET  /api/prices/search?q=<model>[&refresh=1]   {results: [list entry + price], lists: {openrouter, litellm: fetched at}, errors}
GET  /api/prices/lookup?source=<list>:<id>[&refresh=1]   {entry, price} (null when the list no longer has it)
POST /api/prices/reprice            {} → {message, jobs: [one line per changed job]}   (runs `job.py reprice` with the saved prices)
```

`working.tail` holds the last 80 lines, at most 48 KB, of a running agent's log.
`waiting` is `{role, model, until, saving}` while the runner holds a run of the
job for cheaper hours (`saving` is the share saved, 0.5 = half), else null. It
is null as soon as the job has `run_now`.

`runner` = `{running, stopping, pid, started, beat, watch, issue, phase,
active, stopped}` while one runs, else `{running: false, last}`. In
`/api/state` each job also has `stopped` (the first line of the reason in
`runs/stopped.md`, or null). Start launches `run.py --watch` in its own
process group with output to `factory/jobs/_runner/runner.log`; it keeps
running when the dashboard stops.

`project` = `{name, repo, base_branch}`. `preflight` in `/api/state` is the
last result or null.
