# Installation

How to install auto-factory into a project and keep it up to date. For the
settings you adjust afterwards, see [Configuration](configuration.md).

> Want a coding agent to do the install? Point it at [INSTALL.md](../INSTALL.md),
> which is written as step-by-step instructions for an agent.

## Prerequisites

- **Python 3.10 or later**, available as `python` on `PATH`. The factory uses the
  standard library only, so there is nothing to `pip install` for it.
- **Git**.
- **GitHub CLI (`gh`)**, logged in (`gh auth status`) with an account that can
  push and manage labels on the target repository.
- A **target repository** whose `origin` is on GitHub, with its default branch pushed.
- An **agent CLI** that can run without prompts: Claude Code, Codex, or another
  tool (see [Using another agent CLI](usage.md#using-another-agent-cli)).
- Recommended: **ripgrep** (`rg`). Agents search with it first; if it is missing,
  the runner puts Codex's bundled `rg` on the agents' `PATH` when available.
- Optional: **Playwright for Python**, so reviewers can take signed-in screenshots.
  Without it, they review from code and say so.

  ```bash
  pip install playwright
  python -m playwright install chromium
  ```

Works on Windows (cmd, PowerShell or Git Bash), macOS and Linux.

## 1. Get auto-factory

Clone or copy this package somewhere on your machine. There is nothing to build.

## 2. Install it into your project

```bash
python install.py "/path/to/your-repo" --profile web-app
```

The installer:

- copies `template/` into the repository, and refuses to overwrite existing files;
- adds the runtime folders (`factory/jobs/`, `factory/config-history/`,
  `factory/archive/`, `factory/PAUSE`, `.worktrees/`) to `.gitignore`;
- appends the chosen profile as a `## Factory profile` section in `AGENTS.md`
  and makes `CLAUDE.md` import it (`@AGENTS.md`);
- sets `git config core.longpaths true`;
- never commits, pushes or talks to GitHub. It prints the remaining steps.

Available profiles: `backoffice`, `web-app`, `api-service`, `library`,
`mobile-app`, `data-pipeline`, `blank`. See [profiles/README.md](../profiles/README.md).

### Shared or local: should the factory's files be in git?

Tracking them is not required. The scripts and agents run from your project
folder, and each job starts from a clean copy of your base branch that only
needs your app's code. Choose how you install:

| | Shared (default) | Local (`--local`) |
|---|---|---|
| The factory's files | committed, so everyone who clones gets them | kept out of git on this machine only |
| Where they are ignored | runtime folders in `.gitignore` | everything in `.git/info/exclude`, which is never committed |
| Settings (`config.json`) | shared, with history in git | this machine's own |
| Other machines | ready after a pull | each runs `install.py --local` and sets up its own |
| Best for | a team, several machines | one person on one machine |

```bash
python install.py "/path/to/your-repo" --local --profile web-app
```

- **What it changes:** a local install leaves `.gitignore` alone, and git sees
  no new files. `AGENTS.md` and `CLAUDE.md` are excluded too when the install
  created them. When they already exist and are tracked, their new lines show
  as a change: commit them, or leave them uncommitted.
- **Upgrades:** `--upgrade` stays local by itself.
- **Factory already committed:** an exclude can't hide files git already
  tracks. The installer says so and prints the `git rm -r --cached …` that
  stops tracking them; the files stay on disk.
- **Going back to shared:** delete the `auto-factory` block from
  `.git/info/exclude` and run `install.py --upgrade`.

## 3. Tailor the project profile

Open `AGENTS.md` and replace every `[bracketed]` part of the Factory profile:
what the project is, roles, sensitive areas, where authorization and data rules
live, UI conventions and how to verify. Write `None` or `No UI` where a section
does not apply; agents skip those checks. Keep it short, since every agent reads
it on every job.

## 4. Create the GitHub labels

```bash
gh label create factory --color 5319E7 --description "Build this with the factory"
gh label create factory:needs-info --color FBCA04 --description "The factory asked the author"
gh label create factory:needs-human --color D93F0B --description "The factory needs a human decision"
```

## 5. Commit and push

Commit the installed files and push them to the base branch. Jobs branch from
`origin/<base_branch>`. With `--local` there is nothing to commit; skip this
step.

## 6. Set the check steps

```bash
python factory/bin/serve.py
```

Open the printed link, add your check steps under **Settings → Checks**, and
press **Test on main**. With no check steps the gate refuses to run, unless you
turn on "No automated checks", which then sends every job to you.

If your checks need a database or an env file, set up a per-job environment as
described in [Configuration](configuration.md#per-job-environment-envfactory).

## Upgrading

```bash
python install.py "/path/to/your-repo" --upgrade
```

This replaces the scripts and dashboard but keeps `config.json`,
`seed-users.json` and your agent and skill prompts. Add `--prompts` to take the
newest prompts too; your old ones are saved to `factory/archive/prompts-<time>/`
first.

After an upgrade:

- If a runner is working with the old code, the installer says so. Press
  **Stop** in the dashboard (then **Stop now** if it waits on an agent), and
  **Start** again.
- If `serve.py` was running, a bar in the dashboard asks you to restart it.

## Deployment

auto-factory is not a hosted service and has no build or production mode.
Installing it into a repository and committing the result is the whole
deployment. It never deploys the projects it works on; it stops at merging a pull
request. The dashboard is meant for the machine running the factory and binds to
`127.0.0.1` only.

Next: [Usage](usage.md).
