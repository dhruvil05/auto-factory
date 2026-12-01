# auto-factory

Turn labeled GitHub issues into reviewed pull requests with a team of AI agents.

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Dependencies: standard library only](https://img.shields.io/badge/dependencies-stdlib%20only-2ea44f)
![Version 0.7.0](https://img.shields.io/badge/version-0.7.0-informational)

## Overview

auto-factory installs into an existing GitHub repository. Label an issue
`factory` and agents decide whether it is worth building, write a spec,
implement it on its own branch, run your checks, review it and open a pull
request. The approver merges what it is allowed to; everything else waits for
you with a specific question.

It automates the triage-to-PR loop for small and medium issues while keeping a
human in control: auto-merge starts off, and data, access and integration
changes always go to a person. It runs on Claude Code or any other agent CLI
(Codex, DeepSeek, …).

## Key features

- **Ten agent roles:** intake, spec writer, implementer, approver and six
  reviewers (code, UX, UI, security, data, access), routed by risk and area.
- **Deterministic spine:** scripts own job state, labels, merges and the check
  gate; agents only write their result files.
- **Isolation per job:** its own branch, worktree, ports, `.env` and database.
- **Any agent CLI:** run inside Claude Code (`/factory run`) or with `run.py`,
  with a different tool per role if you want.
- **Local dashboard:** a searchable board, a Dashboard tab of statistics and
  cost estimates for upcoming tasks, live agent output, exact tokens and cost
  per agent, settings, and runner and per-job controls.
- **Feedback anywhere:** answer in the dashboard or with `/factory …` on the PR;
  browser and webhook alerts when a job needs you.
- **Project profiles** for backoffice apps, web apps, APIs, libraries, mobile
  apps and data pipelines.

## Technology stack

Python 3.10+ (standard library only) · Git worktrees · GitHub CLI (`gh`) ·
Claude Code, Codex or another agent CLI · a single-page HTML/JavaScript
dashboard · optional Playwright for screenshots.

## Preview

![A job's page: each step the agents took, and the tokens and cost per agent](docs/screenshots/job.png)

![The board, with jobs grouped by stage and a spending summary](docs/screenshots/board.png)

![The Dashboard tab: statistics, and estimates of what upcoming tasks will cost](docs/screenshots/dashboard.png)

![Settings: models per agent, and review and merge rules by risk](docs/screenshots/settings-review.png)

More screens are in [Usage](docs/usage.md#the-dashboard) and
[Configuration](docs/configuration.md#settings-pages).

## Quick start

Requires Python 3.10+, Git, a logged-in `gh`, and an agent CLI.

```bash
# 1. Install into your repository with a starter profile
#    (add --local to keep the factory out of git on this machine)
python install.py "/path/to/your-repo" --profile web-app

# 2. In your repository: fill in the [bracketed] parts of AGENTS.md,
#    create the labels the installer printed, then commit and push
#    (nothing to commit with --local).

# 3. Open the dashboard, set your check steps and press "Test on main"
python factory/bin/serve.py

# 4. Label an issue `factory`, then press Start in the dashboard, or:
python factory/bin/run.py --watch
```

See the [installation guide](docs/installation.md) for every step.

## Documentation

| Guide | Contents |
|---|---|
| [Installation](docs/installation.md) | Prerequisites, installing into a project, labels, upgrading |
| [Configuration](docs/configuration.md) | `config.json`, settings pages, per-job environment, agent tools, alerts |
| [Usage](docs/usage.md) | Running the agents, the dashboard, answering and controlling jobs |
| [Architecture](docs/architecture.md) | Components, job stages, pipeline, scripts, design and safety |
| [Dashboard API](docs/api.md) | The local JSON API behind the dashboard |
| [Development](docs/development.md) | Code organization, rules for changes, contributing |
| [Testing](docs/testing.md) | Running the test suite and how it is built |
| [Troubleshooting](docs/troubleshooting.md) | Common problems and fixes |

Reference documents: [CONTRACTS.md](CONTRACTS.md) (fixed interfaces between the
pieces), [PLAN.md](PLAN.md) (original design), [INSTALL.md](INSTALL.md)
(install instructions for a coding agent), [profiles/](profiles/README.md)
(project profiles).

## License

No license has been specified yet; the repository has no `LICENSE` file.
