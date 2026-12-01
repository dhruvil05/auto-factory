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
| No cost shown for a model | The tool reports tokens only (Codex) | Under **Settings → General → Prices**, press **Find** for the model, or type its price |
| The cost differs a little from the provider's dashboard | A price differs from what the provider charges (peak hours, or the wrong entry picked), or the provider rounds to whole cents | Check the row against the provider's price page; with **Find**, pick the entry with matching prices and peak hours; compare with the provider's exported usage, which has more decimals |

## Runner and agents

| Problem | Likely cause | Solution |
|---|---|---|
| `/factory run` refuses to start | A runner (`run.py`) is already working on the project | Use the dashboard, or `python factory/bin/run.py stop` |
| An agent tool is not found or misconfigured | Wrong command or model names | Run `python factory/bin/run.py doctor` and fix **Settings → Agent tools** |
| Codex asks for approval, or `$factory run` stops early | `run.py --watch` needs network access and starts other processes | Approve it, or press **Start** in the dashboard, or run `python factory/bin/run.py --watch` in a terminal |
| A job shows as stopped | The runner stopped it (see `runs/stopped.md` in the job folder) | Fix the cause, then **Retry** |
| The **Working now** card shows no output with Claude Code | Claude Code with JSON output prints only when it finishes | Wait for the run to end |
| Reviewers say they reviewed from code only | Playwright is not installed (`shot.py` exits with code 3) | `pip install playwright` and `python -m playwright install chromium` |
| Text piped to `put.py` from Windows PowerShell arrives garbled | PowerShell sends piped text as ASCII by default | Start the command with `$OutputEncoding = [Text.UTF8Encoding]::new($false);` |
| `/factory` comments on a PR are ignored | Only the account the factory runs as (the `gh` login) counts | Comment from that account, or answer in the dashboard |

## Known limitations

- The DeepSeek preset is not verified; set the real command for your tool.
- Without check steps, every job goes to a human.
- The factory needs GitHub (through `gh`); other hosts are not supported.
