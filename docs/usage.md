# Usage

How to run the factory and work with its jobs. Commands are run from the root of
the repository the factory is installed in.

## Contents

- [A typical workflow](#a-typical-workflow)
- [Running the agents](#running-the-agents)
- [The dashboard](#the-dashboard)
- [Answering a job](#answering-a-job)
- [Controlling jobs](#controlling-jobs)
- [Images in issues](#images-in-issues)
- [Using another agent CLI](#using-another-agent-cli)

## A typical workflow

1. Open an issue describing the change and label it `factory`.
2. Press **Start** in the dashboard, or run `/factory run` in Claude Code.
3. Intake accepts the issue, rejects it, or asks the author a question on the
   issue (label `factory:needs-info`). When the author answers, the job continues.
4. The job moves through spec, implementation, gate and review. The board shows
   where it is.
5. If the approver may auto-merge, it merges. Otherwise the job waits for you
   (label `factory:needs-human`) with a specific question. Only the commit
   that passed the gate and the reviews is merged.
6. Answer with feedback (another round starts) or reject it.

## Running the agents

There are two ways to run the agents. Both use the same state machine and files,
so a job can switch between them between runs. Only one orchestrator works on a
project at a time.

### Inside Claude Code or Codex

```text
/factory run          every open `factory` issue, `concurrency` at a time
/factory run 12       one issue
/factory <anything>   ask about jobs, give feedback on one, reject one, file a feature
```

In Codex the same skill is `$factory run`, `$factory run 12` or
`$factory <anything>` (or pick it in `/skills`):

| | Claude Code | Codex |
|---|---|---|
| Skill file | `.claude/skills/factory/SKILL.md` | `.agents/skills/factory/SKILL.md` |
| Who runs the agents | Claude Code's own subagents | `factory/bin/run.py`, started by the skill |

In Codex the skill hands `run` to `run.py --watch`, which needs network access
and starts other processes, so Codex asks you to approve running it outside its
sandbox. The Codex skill only runs when named (`allow_implicit_invocation: false`),
because it opens and merges pull requests.

`/factory run` in Claude Code keeps watching too (with `job.py wait`), and
refuses to start while a runner is on.

### With the runner

`run.py` is a script version of the orchestrator that works with any agent CLI:

```bash
python factory/bin/run.py doctor    # check settings and that the agent tools are installed
python factory/bin/run.py --watch   # keep working the queue until stopped
python factory/bin/run.py           # one pass: until nothing can move without a person
python factory/bin/run.py 12        # one issue
python factory/bin/run.py status    # is a runner on, and what is it doing?
python factory/bin/run.py stop      # stop after the current steps (add --now to end running agents)
```

Pressing **Start** in the dashboard runs `run.py --watch` in its own process; it
keeps running when the dashboard stops. In watch mode the runner:

- picks up feedback, answers to intake's questions, resumed or retried jobs and
  new issues within seconds (GitHub is polled every `runner.poll_seconds`,
  default 60);
- runs each job independently, so one job waiting or failing never stops the others;
- keeps going until **Stop** (finish the steps in progress) or **Stop now** (end
  the running agents).

With [Cheaper hours](configuration.md#cheaper-hours) on, the runner holds a run
that would start while its model costs more, until the price drops. The job's
card shows when it will start, and **Run now** on its page starts it at once.

## The dashboard

```bash
python factory/bin/serve.py              # default port 8000
python factory/bin/serve.py --port 8010
```

Open the printed link. It carries a private token required for every API call,
so keep it private.

### Board

Every job by stage: planning, building, reviewing, waiting for you, done. The top
bar starts and stops the runner and pauses the whole factory; the summary adds up
what all jobs spent in money and tokens.

- **Needs you:** every job that can't move without you, in one lane (first on
  phones): approved jobs waiting for your merge, jobs that stopped for a
  decision, and jobs the runner stopped after a failure, each with the reason
  in a sentence. A job the runner stopped is listed first; open it, fix the
  cause, then press **Retry**.
- **The Needs you button** in the top bar shows the same count on every page
  and lists those jobs when pressed. The count is also in the browser tab's
  title, like `(2) my-app · Board`. Jobs that wait for the issue's author are
  in the lane but not in this count, because you can't move them.
- **Runner is off:** when no runner is working, a note above the board says
  so, with how many jobs in progress aren't moving and **Start the runner**.
  **Hide** is for when you run the agents another way (`/factory run`); the
  note comes back after the runner has run and stopped again.
- **Bars under the top bar** report what stops the whole factory: a settings
  file that isn't valid (with what is wrong and a link to Settings), a job
  whose file can't be read, or a lost connection.
- **Search:** the box filters the Board and List views as you type. It matches
  the title, issue number (`#15`), PR (`pr 16`), stage, risk, area, and words
  like `paused`, `stopped` or `waiting`. Every word must match. `/` jumps to
  the box, and Esc clears it.
- **Scrolling:** from tablet width up, the page stays still. Each lane (or the
  list) scrolls on its own, so the header, summary and search stay in view.
  Phones scroll the page as usual.
- **Refresh:** the board refreshes every few seconds without losing your
  search or scroll position. It keeps refreshing while Settings has unsaved
  edits; your edits are left alone.

![The board, with jobs grouped by stage and a spending summary](screenshots/board.png)

### Dashboard tab

Statistics about the factory's work, plus estimates for the tasks still to
come. Everything is worked out from the job data the page already has: nothing
new is fetched, no agent runs, and it costs no tokens. The range control at the
top (7, 30 or 90 days, or All) scopes the tiles and charts.

- **Tiles:** jobs, merged and the success rate, spent with the cost per merged
  job, tokens with the cached share, what the cache saved, and the median time
  from issue to merge. Each tile has a small trend line.
- **Estimates for upcoming tasks:** built from every merged job, whatever the
  range.
  - **A typical task:** the median cost and tokens, the usual range (the middle
    half of jobs), time to merge, rounds, and the typical cost by risk.
  - **Open jobs to finish:** what the jobs in progress are likely to cost on
    top of what they have spent.
  - **Next N tasks:** type a number to see what that many tasks would likely
    cost, with a range and tokens.
  - **Next 30 days at your pace:** your pace over the last four weeks, carried
    forward.
  - A line chart of spending so far, with the projection and its usual range
    after today.
- **Cost vs tokens, per job:** one dot per job, with your average cost per
  million tokens as a line. Click a dot to open its job.
- **Average time in each stage:** working stages in pipeline order, and how
  long jobs waited on people.
- **Where each job's tokens go:** the newest jobs, split by implementer,
  reviewers, intake and spec, and approver.
- **Jobs started per day** (weeks over a range longer than two months), with
  merged jobs in the darker part.
- **Jobs by outcome** and **Cost by model:** the model each agent really used.

Hover or tab to any mark for its numbers. Each card's **Table** button shows the
same numbers as a table. Costs match each job's Cost card: reported by the agent
tool, or estimated from Settings → Prices as they were when each run finished
(marked ≈). Estimates assume upcoming
tasks look like the finished ones, so they get better as more jobs merge.

![The Dashboard tab: tiles, estimates for upcoming tasks with a 30-day projection, cost vs tokens, stage times, token split, jobs per day, outcomes and models](screenshots/dashboard.png)

### A job's page

The progress track, then each step the agents and scripts took, newest at the
bottom. Failures, warnings and the latest step start open; **Expand all** and
**Collapse all** sit next to the heading.

The side panel shows who reviews the job and whether it may merge on its own.
The **Cost** card shows input, cached share and output tokens, plus runs, tokens
and cost per agent. Below the steps are the job's files, the runner's records of
each agent run, and the images from the issue.

The card shows costs to three decimals ($0.110), and says where each one comes
from:
- **Reported by the agent tool:** what the tool says the run cost (Claude Code,
  or a tool with a reported-cost pattern).
- **≈ Estimated:** the tool's exact token counts priced with
  [Settings → Prices](configuration.md#prices), turn by turn at the price of
  that hour. The estimate is as exact as the prices you set. Your provider's
  own dashboard may round to whole cents.

While an agent runs, a **Working now** card shows who is working, with which
tool and model, for how long, its tokens so far and the last lines of its
output, updated every 5 seconds. **Full log** opens all of it. Claude Code with
JSON output prints only when it finishes, so the card waits for it.

![A job's steps and its Cost card](screenshots/job.png)

Pages use the whole window on large screens and work at phone width. The sun or
moon button in the top bar switches between dark and light.

<p>
  <img src="screenshots/job-phone.png" alt="A job's page at phone width" width="260">
  &nbsp;
  <img src="screenshots/job-light.png" alt="A job's page in the light theme" width="560">
</p>

The screenshots come from a demo project with three real jobs that Codex ran on
DeepSeek models. Their costs use prices entered in Settings.

## Answering a job

When a job waits for you, answer it on its page in the dashboard, or on its pull
request:

- Comment `/factory <what to change>`, or start a review whose message begins
  with `/factory`. The review's line comments go along as `path line N: comment`.
- `/factory reject <why>` rejects the job and closes the PR.

The runner picks it up within a minute, writes it as the next `feedback-N.md`,
replies on the PR and starts the next round. Only comments from the account the
factory runs as (the `gh` login) count; anyone else's `/factory` is ignored,
because feedback becomes the implementer's instructions.

## Controlling jobs

Each job's page has **Pause** (finish the current step, then hold), **Stop now**
(end its running agent; the step starts over when resumed), **Resume**, and
**Retry** for a job the runner stopped. The same actions work from the command
line:

```bash
python factory/bin/job.py summary          # table of jobs
python factory/bin/job.py pause 45         # hold job #45 after its current step
python factory/bin/job.py pause 45 --now   # hold it now, stopping its agent
python factory/bin/job.py unpause 45       # resume it
python factory/bin/job.py retry 45         # retry a job the runner stopped
python factory/bin/job.py run-now 45       # don't wait for cheaper hours with this job
python factory/bin/job.py pause            # stop all new work (writes factory/PAUSE)
python factory/bin/job.py unpause          # allow new work again
python factory/bin/job.py archive 45       # zip a finished job into factory/archive/
```

`<job>` is either a job id (`045-add-a-priority-column`) or an issue number
(`45`). Each script's docstring, at the top of the file, lists all its commands;
see [Architecture](architecture.md#scripts) for what each script does.

## Images in issues

Screenshots and mockups pasted into an issue (and the author's comments) are
downloaded with your `gh` login into the job's `attachments/` folder, and
`issue.md` points at them. Intake, the spec writer, the implementer and the
UI/UX reviewers are told to open them. Only GitHub-hosted PNG, JPEG, GIF and WebP
images are fetched (at most 20, 10 MB each). The job page shows them under
"Images from the issue".

## Using another agent CLI

The factory does not need Claude Code. Choose the tool under **Settings → Agent
tools** (see [Configuration](configuration.md#agent-tools)): one default tool for
every role, and optionally a different tool per role, for example Codex
implements and Claude reviews.

Any CLI works if it can run non-interactively, read a prompt from stdin or a
file, use a shell, and edit files in the working folder. The agents'
instructions stay in `.claude/agents/*.md` for every tool. The runner adds a
short tool-neutral preamble (with the shell's rules on Windows), copies the
files and the diff each agent judges into its prompt (see
[Configuration](configuration.md#agent-tools)), runs the gate's dry run after the implementer,
pushes and opens the PR itself when a sandbox blocks the network, and reverts
code changes made by agents that should only read. Tools without a working
editor can pipe text to `factory/bin/put.py`.

Give each tool only the permissions its role needs: the implementer edits and
commits in its worktree; every other agent writes one file in the job folder.
