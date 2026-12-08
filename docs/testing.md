# Testing

The tests use Python's built-in `unittest`; nothing needs installing. They do not
need network access or a GitHub account.

## Running the tests

Run from the `tests` folder, since the modules import their helpers from it:

```bash
cd tests
python -m unittest -v
```

One module, or one test class:

```bash
cd tests
python -m unittest -v test_units
python -m unittest -v test_units.RouteTest
```

The full suite takes several minutes; the runner and watch tests wait on real
processes and timers.

## Test modules

| Module | Covers |
|---|---|
| `test_units.py` | Config validation, local-env checks, routing and cost |
| `test_install.py` | `install.py`: profiles into `AGENTS.md`/`CLAUDE.md`, upgrades and prompt refresh |
| `test_put.py` | `put.py` and the harness's token savers: job files in the prompt, safe fences, ripgrep on `PATH` |
| `test_images.py` | Issue images: discovery, allowed hosts, real-image checks, `issue.md` links |
| `test_flow.py` | End-to-end runs of the scripts against a throwaway repository |
| `test_runner.py` | `run.py` driving a fake agent CLI end to end |
| `test_safety.py` | What an agent must not be able to do: edit `job.json`, write another step's file, merge an unchecked commit, spend past a cap |
| `test_resilience.py` | A damaged `job.json`, GitHub failing in the middle of a stage change, locks given back by `job.py wait` |
| `test_cost_items.py` | Waiting for cheaper hours and `job.py run-now`, the shell rules per tool, and what the runner copies into each agent's prompt (files, settings, the diff) |
| `test_watch.py` | Watch mode, per-job pause/stop/retry, start/stop from the dashboard |
| `test_serve.py` | Dashboard auth, host check, settings saves, file access |
| `test_alerts_feedback.py` | Alerts (event log, webhook) and `/factory` feedback on PRs |

## Test helpers

- [tests/sandbox.py](../tests/sandbox.py) builds a throwaway project with a bare
  `origin`, installs the factory into it, and wires up the fake `gh`.
- [tests/fake_gh.py](../tests/fake_gh.py) stands in for the GitHub CLI. Its state
  lives in a JSON file named by `$FAKE_GH_STATE`. It supports only the calls the
  factory makes; unknown calls exit 2, so a test notices when the scripts start
  using something new.
- [tests/ghstate.py](../tests/ghstate.py) reads and writes that JSON file under
  a lock, because a runner's threads and a test's own commands call the fake
  `gh` at the same time.
- [tests/fake_agent.py](../tests/fake_agent.py) stands in for an agent CLI. It
  reads the prompt, works out the job and role from the header line, and writes
  the file that role must leave. `$FAKE_AGENT_PLAN` steers its behaviour per issue.
- The scripts find the stand-ins through `FACTORY_REPO` and `FACTORY_GH`
  (see [Configuration](configuration.md#environment-variables)).
