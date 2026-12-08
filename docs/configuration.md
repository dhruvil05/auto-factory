# Configuration

Settings live in `factory/config.json` in the target repository. Edit them from
the dashboard (`python factory/bin/serve.py`); saved settings are validated and
written back to the file, and previous versions are kept in
`factory/config-history/`. Commit `config.json` so everyone running the factory
shares the same settings.

## Contents

- [config.json](#configjson)
- [Settings pages](#settings-pages)
- [Per-job environment (.env.factory)](#per-job-environment-envfactory)
- [Test users](#test-users)
- [Agent tools](#agent-tools)
- [Alerts](#alerts)
- [Environment variables](#environment-variables)

## config.json

The defaults are in [template/factory/config.json](../template/factory/config.json).
The full schema is in [CONTRACTS.md](../CONTRACTS.md#configjson-validated-by-factorylibconfigpy-the-dashboard-edits-it).

| Key | What it controls |
|---|---|
| `base_branch`, `merge_method` | Branch that jobs start from and merge into; `merge`, `squash` or `rebase` (must be allowed by the repository) |
| `concurrency`, `max_rounds` | Jobs running at once (default 1); implement/review rounds before escalating (default 3) |
| `labels` | The queue, needs-info and needs-human label names |
| `models` | Model per agent role |
| `routing` | Per risk level (`low`, `medium`, `high`): code reviewer model, `auto_merge`, `light_review` |
| `surface_reviewers`, `always_human_surfaces` | Extra reviewers per area; areas that always need a human (default: data, access, integration) |
| `checks`, `checks_none_ok` | The gate's check steps; whether running with no checks is allowed |
| `env` | Per-job environment: `.env` template, database name, `db_create`/`db_drop`/`migrate`/`seed`/`dev_server` commands, `login_path`, allowed local hosts |
| `ports` | Base port and step per job (default 5100, 10) |
| `protected_paths`, `diff_budget` | Gate rules: paths a job may not change; max lines and files per risk |
| `cost_caps_usd`, `prices_usd_per_mtok` | Optional cost caps per job and per 24 hours; model prices for cost estimates |
| `runner` | Default agent tool, per-role tools, agent timeout, GitHub poll interval, and each tool's command template |

## Settings pages

The dashboard's Settings shows everything in `config.json` in five sections.

Each section is a column of cards, and each card is a grid of fields: label,
control, then a short help line. Fields share a row and grow to fill it: four
across on a wide screen, two on a laptop, one on a phone. Lists such as check
steps, prices and the risk table use the whole card. On a phone, the section
tabs wrap above the page.

<p>
  <img src="screenshots/settings-phone.png" alt="Settings on a phone: Review and merge" width="260">
</p>

**Checks**: the gate's check steps, run before review and again before merging,
and **Test on main** to try them on the base branch.

![Settings: check steps and the Test on main button](screenshots/settings-checks.png)

**Environment**: the per-job `.env` template and the database, migrate, seed,
dev server and drop commands (see below).

**Review & merge**: the model for each agent and a table with one row per risk
level: the code reviewer, **Auto-merge** and **Light review**. Light review gives UI work the UI
reviewer only (not UX too); security, data and access reviewers always stay, and
high risk always gets every reviewer.

![Settings: model per agent, auto-merge and light review per risk](screenshots/settings-review.png)

**Agent tools**: which CLI runs the agents, a different tool per agent if you
want, and each tool's command and model names.

![Settings: which CLI runs the agents, per role](screenshots/settings-agent-tools.png)

**General**: git and shell, limits and cost caps, **Prices** and **Alerts**.

### Cost caps

Both caps are empty (off) by default. Set them under **Settings → General →
Limits**.

- **Cost cap per job:** a job that reaches it goes to you. The runner checks
  between steps, and also every few seconds while an agent works when the tool
  reports its usage as it goes (Codex does; Claude Code reports at the end of
  each step). It ends the agent as soon as the job reaches the cap.
- **Spend cap per 24 hours:** no new job starts once the agent runs of the
  last 24 hours add up to it. Running jobs finish.
- A cap needs a price for every model in use. If a job used a model with no
  price, the factory can't tell what it cost, so the job stops with
  `cost cap … can't be checked` until you add the price under **Prices** (or
  remove the cap). Then press **Retry** on the job.

### Prices

Prices are in USD per million tokens, one row per model. They let tools that
report only tokens (Codex, for example) get a cost too. Models used on jobs
without a price show up as one-click buttons.

A row prices the model with exactly that name, and dated or versioned names of
it (`claude-opus-5-5` also prices `claude-opus-5-5-20261101`). It doesn't
price a different model whose name merely starts the same way: with a row for
`gpt-5`, `gpt-5-mini` still needs its own row.

- **Find** searches two free public price lists for the model:
  [OpenRouter's](https://openrouter.ai/models) and
  [LiteLLM's](https://github.com/BerriAI/litellm). Together they cover
  thousands of models from every major provider. Pick the entry whose prices
  match your provider's price page, because the same model costs different
  amounts at different providers. **Use** fills the row in, including the hours
  when the model costs more. OpenRouter lists those hours. LiteLLM lists one
  price, so for DeepSeek's own API the factory adds the hours from DeepSeek's
  price page: half price off-peak, and LiteLLM's price in peak hours.
- **Different price at set hours:** under each row you can add, change or
  remove hours with other prices, for any provider. For example, DeepSeek
  charges twice as much on weekdays from 01:00 to 04:00 and from 06:00 to
  10:00 UTC. Times are in UTC, and a window may run past midnight. A blank
  price in a window uses the row's price. Codex runs are priced turn by turn,
  at the price of the hour each turn happened, so a run that crosses into peak
  hours is priced right.
- **Refresh prices** reads the newest prices for every row that came from a
  list. A number you edit by hand makes that row your own price, which Refresh
  leaves alone.
- The lists are downloaded only when you press Find or Refresh, then kept for
  a day in `factory/jobs/_prices/`. Nothing about you or your project is sent.
- **Reprice past jobs:** a finished run keeps the cost it had with the prices
  of that day, so changing a price doesn't change what past jobs cost. Press
  **Reprice past jobs** (after **Save settings**) to apply the saved prices to
  every past run, for example after correcting a wrong price. Costs a tool
  reported itself never change. The same from a terminal:
  `python factory/bin/job.py reprice`.

### Cheaper hours

When a model costs more at set hours (a price row with hours, like
DeepSeek's), the runner can wait for the cheaper ones. Turn it on under
**Settings → Agent tools → Cheaper hours**; it is off by default.

- **Wait for cheaper hours before an agent starts:** a run that would start in
  dearer hours waits until the price drops. It waits only when that saves at
  least 5%.
- **Wait at most** (1 to 24 hours, default 4): after that the run starts
  whatever the price. If the price doesn't drop within that time, the run
  starts at once.
- A waiting job says so on its card, with the time it will start. Its page has
  **Run now**, which starts it at today's price; that job doesn't wait again.
  From a terminal: `python factory/bin/job.py run-now <job>`.
- Only the start is timed: a run that begins in cheap hours may go on into dear
  ones. A waiting job keeps its place, so with `concurrency` 1 the next issue
  waits too. Pausing the job, or stopping the runner, ends the wait.
- The runner needs to know the model to look up its price. For a tool with no
  model names set (it uses its own default), the runner uses the model that
  tool last reported, so the first run of a new tool never waits.
- It works with `run.py` (the dashboard's **Start**). `/factory run` inside
  Claude Code doesn't wait.

In `config.json`: `"runner": {"off_peak": {"wait": true, "max_hours": 4}}`.

**Reported cost** (Settings, Agent tools, a tool's **Advanced**): if a tool
prints what a run cost, give a pattern such as `Cost: \$([0-9.]+)`. That amount
is used instead of an estimate. Claude Code reports its cost already.

![Settings: limits, cost caps and prices per million tokens](screenshots/settings-prices.png)

## Per-job environment (.env.factory)

If your app needs a database or env file to run its checks, create a
`.env.factory` template in the repository root with **local-only** values. Each
job gets its own `.env` written from it, and `env.db_create`, `migrate` and
`seed` run for the job's own database. Commands and the template can use these
placeholders, which are also exported as `FACTORY_*` environment variables:

| Placeholder | Environment variable | Value |
|---|---|---|
| `{JOB}` | `FACTORY_JOB` | Job id, for example `045-add-a-priority-column` |
| `{N}` | `FACTORY_N` | Job number |
| `{PORT}` | `FACTORY_PORT` | The port for this job and role |
| `{DB}` | `FACTORY_DB` | The job's database name (default `{project}_job_{n}`) |
| `{WORKTREE}` | `FACTORY_WORKTREE` | The job's worktree path |

Example with safe, local-only values:

```dotenv
DATABASE_URL=postgres://localhost:5432/{DB}
PORT={PORT}
```

Any value that points at a host not in `env.local_hosts` (default `localhost`,
`127.0.0.1`, `::1`) is refused before a command runs.

## Test users

`factory/seed-users.json` describes test-only users per role, so reviewers can
sign in for screenshots with `shot.py`. Alternatively set `env.login_path` to a
dev-only sign-in URL such as `/dev-login?as={ROLE}`. The file format is in the
docstring of [template/factory/bin/shot.py](../template/factory/bin/shot.py).
Never put real accounts there.

## Agent tools

`runner.harness` is the default tool for every role; `runner.role_harness`
overrides it per role. Each entry under `runner.harnesses` has a command
template (`cmd`), how the prompt is passed (`stdin` or `file`), the output format
and the model names. Presets:

| Tool | Status |
|---|---|
| Claude Code (`claude -p`) | Verified preset (checked against Claude Code 2.1.286); records cost per agent |
| Codex (`codex exec`) | Preset; used with Codex 0.170 and DeepSeek models. Exact tokens come from Codex's session files. Compare with your `codex exec --help` and set model names |
| DeepSeek (`deepseek exec`) | Preset, **not verified**: DeepSeek's terminal agents differ; set the real command |

After changing tools, run `python factory/bin/run.py doctor`.

**The agent's shell.** The agents' instructions are written for bash. On
Windows most tools give their agent Windows PowerShell, so the runner adds the
differences to the prompt: no `&&`, how to quote a search pattern, how to cut
long output. Claude Code's shell is bash on every system, so it gets none of
that. If the runner guesses wrong for your tool, set `"shell": "powershell"` or
`"shell": "bash"` on its entry under `runner.harnesses` in `config.json`
(default `"auto"`).

**What the runner copies into each prompt**, so agents don't spend turns
fetching it:

| Agent | Copied in |
|---|---|
| Implementer | The spec, its own notes, and the settings it needs (protected paths, checks, diff budget, migrate command). From round 2: the reviews that asked for changes, the failed gate result, or your feedback |
| Reviewers | The spec, the implementer's notes, the gate's result, their own last review, and the change: commit, changed files and diff |
| Approver | Intake's decision, the spec, the implementer's notes, your feedback, the round's gate result and reviews, and the change |

A diff over 30,000 characters is cut to the files that fit, and the rest are
named for the agent to read as needed. Agents with a dev-server port also get
the exact commands for it, or are told there is none (or no Playwright for
screenshots), so they don't find that out by failing.

## Alerts

**Settings → General → Alerts** chooses which events notify you: a job needs
you, intake asked the author something, the runner stopped a job, or a job was
merged or rejected.

- **Browser notifications** work while the dashboard is open in a tab, even in
  the background. Turn them on in each browser you use.
- **Webhook** for Slack, Discord or anything that accepts a JSON POST
  (`{"text": …, "content": …}`). It reaches you even with the dashboard closed.
  A webhook address is a secret, so it is stored only on this machine in
  `factory/jobs/_alerts/settings.json`, never in `config.json`. **Send a test**
  checks it.

## Environment variables

None are required in normal use.

| Variable | Purpose |
|---|---|
| `FACTORY_REPO` | Overrides the repository root (used by tests) |
| `FACTORY_GH` | Path to a stand-in `gh` (used by tests) |
| `FACTORY_IMAGE_HOSTS` | Comma-separated extra hosts allowed for issue images |
| `FACTORY_NO_WEBHOOK` | When set, alerts are logged but not posted to the webhook |
| `CLAUDE_CONFIG_DIR` | Where Claude Code keeps its transcripts (for cost) |
| `CODEX_HOME` | Where Codex keeps its session files (for exact token counts) |
