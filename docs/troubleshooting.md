# Troubleshooting

Common problems and what to do about them. Commands run from the root of the
repository the factory is installed in.

## Installation

| Problem | Likely cause | Solution |
|---|---|---|
| `install: … isn't the root of a git repository` | The path given to `install.py` is not a repository root | Pass the folder that contains `.git` |
| `install: these files already exist` | A previous install is present | Re-run with `--upgrade` |
| `install: the factory needs Python 3.10 or later` | An older Python is on `PATH` | Install Python 3.10+ and make it the `python` on `PATH` |
| `install: --prompts only goes with --upgrade` | `--prompts` on a first install | Drop `--prompts`; a first install always copies the prompts |
| "No Factory profile yet" after installing | Installed without `--profile` | `python install.py "<repo>" --upgrade --profile <name>` |

## Gate and checks

| Problem | Likely cause | Solution |
|---|---|---|
| `gate.py` exits with code 2 and the job does not move | The gate could not run, most often because no check steps are set | Add check steps under **Settings → Checks** and press **Test on main**, or turn on "No automated checks" (every job then goes to you) |
| Nothing starts at all | **Test on main** failed, so the preflight blocks new work | Fix the base branch until the checks pass on it |
| A job fails a built-in rule | It changed a protected path, exceeded the diff budget, or its environment points off this machine | Adjust `protected_paths`, `diff_budget` or `env.local_hosts` in [Configuration](configuration.md), or split the issue |

## Dashboard

| Problem | Likely cause | Solution |
|---|---|---|
| API calls fail with `missing or wrong token` | The page was opened without the token, or `serve.py` restarted and made a new one | Open the exact link `serve.py` printed most recently |
| A bar asks you to restart `serve.py` | The factory was upgraded while `serve.py` ran the old code | Press Ctrl+C, run `python factory/bin/serve.py` again, and open the new link |
| Saving settings returns a conflict | A job is in the gate or merging | Try again in a moment |
| No cost shown for a model | The tool reports tokens only (Codex), or the only price row is for a model with a similar name | Under **Settings → General → Prices**, press **Find** for the model, or type its price. Each model needs its own row |
| A red bar says a job can't be read | Both copies of that job's `job.json` are damaged (a full disk, a file edited or deleted by hand) | Put `factory/jobs/<job>/job.json` back from a backup, or delete that job folder to start the issue again. Other jobs keep running; new issues wait until then |
| Past jobs' costs didn't change after a price edit | A finished run keeps the cost it had with the prices of that day | **Save settings**, then **Reprice past jobs** under **Settings → General → Prices** |
| The cost differs a little from the provider's dashboard | A price differs from what the provider charges (peak hours, or the wrong entry picked), or the provider rounds to whole cents | Check the row against the provider's price page; with **Find**, pick the entry with matching prices and peak hours; compare with the provider's exported usage, which has more decimals |

## Runner and agents

| Problem | Likely cause | Solution |
|---|---|---|
| `/factory run` refuses to start | A runner (`run.py`) is already working on the project | Use the dashboard, or `python factory/bin/run.py stop` |
| An agent tool is not found or misconfigured | Wrong command or model names | Run `python factory/bin/run.py doctor` and fix **Settings → Agent tools** |
| Codex asks for approval, or `$factory run` stops early | `run.py --watch` needs network access and starts other processes | Approve it, or press **Start** in the dashboard, or run `python factory/bin/run.py --watch` in a terminal |
| A job shows as stopped | The runner stopped it. The reason is on its card under **Needs you** and in `runs/stopped.md` in the job folder | Fix the cause, then **Retry**. Until then the job keeps its place, so with `concurrency` 1 no new issue starts |
| Jobs are in progress but nothing moves | No runner is working (the top bar says **Runner off**) | Press **Start**, or run `python factory/bin/run.py --watch` |
| A red bar says the settings file isn't valid | `factory/config.json` was edited by hand, or comes from an older version | Open **Settings**, correct the values the bar lists and press **Save settings**, or fix the file by hand |
| A job stopped because GitHub failed in the middle of a step | A comment or label call failed; the stage change wasn't saved | Press **Retry**. The step is made again, and a comment that already went out isn't posted twice |
| A job stops with `cost cap … can't be checked` | A cost cap is set and the job used a model with no price, so its cost is unknown | Add the model's price under **Settings → General → Prices** (or clear the cap), then **Retry** |
| A warning says an agent changed job files that aren't its own | An agent wrote another step's file (a review, the gate's result, the decision), perhaps steered by text in the issue | The runner already put the files back. Read the issue and the PR with care, then merge it yourself or reject it |
| A warning says `job.json` was changed outside the factory's scripts | Something other than `job.py` edited the job's state | The change was undone. The job waits for you to merge it; never edit `job.json` by hand |
| A job waits with "The branch changed after the gate passed" | A commit reached the branch after the gate and reviews saw it | Give feedback to run another round on the new commit, or review and merge it yourself |
| An approved job is held although auto-merge was on when it started | Auto-merge was turned off for that risk, or the settings changed, before the merge | Merge the PR yourself, or turn auto-merge back on for later jobs |
| The **Working now** card shows no output with Claude Code | Claude Code with JSON output prints only when it finishes | Wait for the run to end |
| A job's card says **Waits for cheaper hours** and nothing runs | **Cheaper hours** is on and the model costs more right now | Open the job and press **Run now**, or run `python factory/bin/job.py run-now <job>`. To stop waiting for every job, turn it off under **Settings → Agent tools → Cheaper hours** |
| Cheaper hours is on but jobs never wait | The model's price has no hours, the saving is under 5%, the cheaper time is past **Wait at most**, or the tool has no model names and hasn't run yet | Add the hours to the model's row under **Settings → General → Prices**, or raise **Wait at most**. `python factory/bin/run.py doctor` says what the setting can use |
| Reviewers say they reviewed from code only | No dev server command is set (`env.dev_server`), or Playwright is not installed (`shot.py` exits with code 3). The runner tells the agents, so they don't try | Set the dev server under **Settings → Environment**; `pip install playwright` and `python -m playwright install chromium` |
| Agents' commands fail with `&&` or bash errors on Windows | The runner guessed the wrong shell for the tool | Set `"shell": "powershell"` or `"shell": "bash"` on the tool under `runner.harnesses` in `factory/config.json` |
| Text piped to `put.py` from Windows PowerShell arrives garbled | PowerShell sends piped text as ASCII by default | Start the command with `$OutputEncoding = [Text.UTF8Encoding]::new($false);` |
| `/factory` comments on a PR are ignored | Only the account the factory runs as (the `gh` login) counts | Comment from that account, or answer in the dashboard |

## Known limitations

- The DeepSeek preset is not verified; set the real command for your tool.
- Job files are guarded by the runner (`run.py`). With the `/factory` skill,
  `job.json` is still protected and the merge is still pinned to the gated
  commit, but an agent's edits to other steps' files aren't put back.
- The cost cap can stop an agent mid-step only for tools whose usage can be
  read while they run (Codex). For others it applies between steps.
- An agent tool that runs without a sandbox can write anywhere your account
  can, `.git` included. Keep the tool's sandbox on.
- Without check steps, every job goes to a human.
- The factory needs GitHub (through `gh`); other hosts are not supported.
