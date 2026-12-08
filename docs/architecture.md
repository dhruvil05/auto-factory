# Architecture

How auto-factory is put together. The authoritative interfaces between the
pieces (stages, file formats, the header line, config schema, dashboard API) are
in [CONTRACTS.md](../CONTRACTS.md); the original design is in [PLAN.md](../PLAN.md).

## Contents

- [Components](#components)
- [Job stages](#job-stages)
- [The pipeline](#the-pipeline)
- [Repository layout](#repository-layout)
- [Scripts](#scripts)
- [Design decisions](#design-decisions)
- [Safety model](#safety-model)

## Components

```mermaid
flowchart LR
    GH[("GitHub<br/>issues, labels, PRs")]
    subgraph Repo["Target repository"]
        ORCH["Orchestrator<br/>/factory skill or run.py"]
        AGENTS["Agents<br/>.claude/agents/*.md<br/>via agent CLI"]
        JOB["job.py<br/>(only writer of job.json)"]
        ROUTE["route.py"]
        GATE["gate.py"]
        ENV["env.py / port.py"]
        STATE[("factory/jobs/JOB-ID/<br/>job.json, spec.md,<br/>reviews, runs/")]
        WT[".worktrees/JOB-ID<br/>branch factory/JOB-ID"]
        CFG["factory/config.json"]
        SERVE["serve.py<br/>dashboard on 127.0.0.1"]
    end
    BROWSER["Browser"]

    GH <-- "gh CLI" --> JOB
    ORCH --> AGENTS
    ORCH --> JOB
    ORCH --> ROUTE
    ORCH --> GATE
    AGENTS -- "write job files" --> STATE
    AGENTS -- "code and commits" --> WT
    JOB --> STATE
    JOB --> ENV
    ENV --> WT
    GATE -- "runs checks in" --> WT
    ROUTE --> JOB
    CFG --> ORCH
    CFG --> GATE
    SERVE -- "reads" --> STATE
    SERVE -- "edits" --> CFG
    SERVE -- "Start / Stop" --> ORCH
    BROWSER -- "token-protected API" --> SERVE
```

- The **orchestrator** (the `/factory` skill inside Claude Code, or `run.py` for
  any CLI) starts each agent, checks the file it had to leave, and moves the job
  on with the scripts. It never edits job state itself.
- **Agents** write one result file per step into the job folder. The first line
  of each is machine-read, for example `DECISION: ACCEPT|NEEDS-INFO|REJECT` from
  intake or `VERDICT: PASS|CHANGES` from a reviewer.
- **`job.py`** is the only writer of `job.json`. It checks the files that justify
  each stage change, and performs the GitHub side effects that belong to it
  (labels, comments, the worktree, the job's environment, the merge). It keeps
  its own copy of each `job.json` under `.git/auto-factory/` and trusts only
  that copy.
- **`gate.py`** is deterministic: no agent decides whether checks passed.
- **`serve.py`** reads job state, edits `config.json`, and starts or stops the runner.

## Job stages

```mermaid
stateDiagram-v2
    [*] --> intake
    intake --> needs_info
    intake --> rejected
    intake --> spec
    needs_info --> intake
    needs_info --> rejected
    spec --> implement
    implement --> gate
    implement --> needs_human
    gate --> review
    gate --> implement
    gate --> needs_human
    review --> approve
    review --> implement
    review --> needs_human
    approve --> merging
    approve --> needs_human
    merging --> merged
    merging --> needs_human
    needs_human --> implement
    needs_human --> rejected
    merged --> [*]
    rejected --> [*]
```

Running stages (`intake`, `spec`, `implement`, `gate`, `review`, `approve`,
`merging`) hold a concurrency slot; `needs-info` and `needs-human` wait for a
person; `merged` and `rejected` are terminal. Any unfinished job also becomes
`merged` when its PR is merged on GitHub.

## The pipeline

```text
issue labeled `factory`
  intake            ACCEPT (maybe rescoped) | NEEDS-INFO (asks on the issue) | REJECT
  route.py          reviewers + models from risk and areas; may it auto-merge?
  job.py            worktree, branch, the job's own .env, database, migrations, seed
  spec-writer       spec.md with testable acceptance criteria (and who may do what, if the project has roles)
  implementer       commits, pushes, draft PR "Closes #n", impl.md
  gate.py           your check steps + built-in rules; FAIL goes straight back
  reviewers         code (+ ux, ui, security, data, access by area), all in parallel
  approver          APPROVE → job.py merge (or held for you) | ESCALATE → you
```

Each job gets:

- id `NNN-slug` (next free number, first four words of the issue title);
- branch `factory/<job-id>` and worktree `.worktrees/<job-id>`;
- ports `ports.base + ports.step × n + offset` (implementer 0, UX 1, UI 2, access 3);
- database `env.db_name` with `{project}` and `{n}` filled in.

The gate writes `round-N/checks.md` with each check step's result and the
built-in rules: protected paths, diff budget per risk level, secret scan and
local-only environment.

## Repository layout

```text
auto-factory/
├── install.py                  Install or upgrade the factory in a target repository
├── profiles/                   Starter project profiles
├── template/                   Everything copied into the target repository
│   ├── .claude/
│   │   ├── agents/             intake, spec-writer, implementer, approver, 6 reviewers
│   │   └── skills/factory/     The /factory orchestrator skill (Claude Code)
│   ├── .agents/skills/factory/ The $factory skill (Codex), which drives run.py
│   └── factory/
│       ├── bin/                Command-line scripts
│       ├── factorylib/         Shared Python modules (standard library only)
│       ├── dashboard/          The single-page dashboard served by serve.py
│       ├── config.json         Default settings
│       └── VERSION             Package version printed by install.py
├── tests/                      Unit and end-to-end tests
├── docs/                       This documentation and its screenshots
├── INSTALL.md                  Install instructions written for a coding agent
├── CONTRACTS.md                Fixed interfaces between the pieces
└── PLAN.md                     Original design and build plan
```

In a target repository, runtime state is gitignored: `factory/jobs/<job-id>/`
(job files, `runs/`, `attachments/`), `factory/jobs/_runner/` (lock, state,
`runner.log`), `factory/jobs/_alerts/`, `factory/config-history/`,
`factory/archive/` and `.worktrees/`.

## Scripts

Every script runs as `python factory/bin/<name>.py …` from the target
repository root, prints one line on success, and exits non-zero with a
`<script>: ` error line on refusal.

| Script | Purpose |
|---|---|
| `job.py` | The only writer of `job.json`: queue, create, advance, merge, feedback, reject, pause, retry, wait, archive |
| `route.py` | Turns intake's risk and areas into reviewers and the auto-merge rule |
| `gate.py` | Runs the check steps and built-in rules; `--dry` for the implementer's self-check, `--merge` before merging |
| `env.py` | A job's `.env`, database, migrations, seed, and dev servers |
| `port.py` | Per-job ports; checks and frees them without `lsof` (works on Windows) |
| `shot.py` | Signs in as a seeded test user and screenshots a page (optional Playwright) |
| `run.py` | Tool-neutral orchestrator that drives any agent CLI |
| `serve.py` | The local dashboard and settings server |
| `put.py` | Writes files or applies patches from stdin, for agent tools without an editor |

Modules in `factory/factorylib/`: `config` (load, validate, save with history),
`jobs` (job files and derived values), `gating` (the gate), `harness` (runs one
agent through a CLI), `runner` (runner state), `usage` and `cost` (tokens and
cost), `environment` and `localenv` (per-job environment and its local-only
check), `attachments` (issue images), `alerts`, `lock`, `proc`, `files`, `paths`.

## Design decisions

**Scripts own state, agents own judgment.** Stage changes, labels, merges and
check results go through deterministic scripts; agents only write their result
files. That keeps runs repeatable and auditable.

**Tool-neutral.** The same agent prompts and state machine work inside Claude
Code or with any CLI through `run.py`, and a job can switch between them.

**Project-neutral.** Agent instructions are generic; everything project-specific
lives in the `## Factory profile` section of the target's `AGENTS.md`. Sections
marked `None` or `No UI` switch checks off.

**Cheap by default.**

- Working rules in every agent: search before reading, read only around the
  relevant lines, never dump large or generated files, stop once the task can be
  done, keep outputs short.
- Job files come with the prompt: each role gets current copies of the files it
  needs (files over 20,000 characters are left to read in parts).
- Cache-friendly prompts: instructions first, job details last.
- Re-reviews look only at what changed since the commit a reviewer last saw, and
  a reviewer whose area the diff does not touch passes at once.
- Optional light review drops the UX reviewer on UI work below high risk.
- Exact token counts: Claude Code reports its own usage and cost; for Codex the
  runner reads Codex's session files, which include cached input.

## Safety model

- Only issues labeled `factory` run; adding labels needs triage or write access.
- Issue text reaches agents only as quoted data in `issue.md`, and only the
  author's and operator's comments are included.
- Branches are `factory/*`; merges happen only through `job.py merge` →
  `gh pr merge`. The factory never deploys.
- Auto-merge starts off for every risk level; high risk and data, access and
  integration changes always go to a human.
- An agent can't promote its own work. A `job.json` changed by anything but
  `job.py` is put back from job.py's own copy. The runner puts back any job
  file an agent changed that isn't its own to write (its own review, the
  gate's result, the decision). Either way the job then waits for a person to
  merge it.
- Risk and areas are fixed once intake has routed the job, and auto-merge is
  checked against today's settings again at merge time.
- Only the commit the gate passed can merge: a commit made after the gate
  sends the job to a person, and `gh pr merge` names the exact commit.
- A cost cap that can't see a cost stops the job instead of counting it as $0,
  and the runner ends an agent that takes its job past the cap.

## When things break

- `job.json` is written through a temporary file and flushed to the disk, and
  `job.py` has its own second copy. A file cut short by a crash is written
  again from that copy.
- A job whose files can't be read at all is left out and named in a bar on the
  dashboard. The other jobs go on; new issues wait until you fix or delete it.
- A stage change that fails halfway (GitHub unreachable, a label that doesn't
  stick) isn't saved, and can be made again without a second comment on the
  issue or the PR.
- One job that stops with an error never stops the runner or the other jobs.
- Each job gets its own worktree, database, ports and `.env`; anything pointing
  at a host off this machine is refused before a command runs.
- The gate reads the main checkout's settings, so a branch cannot change its own
  checks, and fails any change to protected paths (`factory/*`, `.claude/*`,
  `.github/workflows/*` by default).
- Only `/factory` comments from the `gh` login count as feedback.
- The dashboard listens on `127.0.0.1` only, checks the `Host` header and
  requires a per-start token. Saving settings never runs a command. See
  [Dashboard API](api.md).
