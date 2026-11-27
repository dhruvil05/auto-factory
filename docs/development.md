# Development

How to work on auto-factory itself. For how it is put together, read
[Architecture](architecture.md) first.

## Code organization

| Path | What to change there |
|---|---|
| `template/` | Everything installed into a target repository: scripts, shared modules, dashboard, agent prompts, skills, default `config.json` |
| `install.py` | The installer and upgrader |
| `profiles/` | Starter project profiles seeded into `AGENTS.md` |
| `tests/` | Unit and end-to-end tests, the fake `gh` and the fake agent CLI |
| `CONTRACTS.md` | The fixed interfaces between scripts, agents, orchestrator and dashboard |

## Rules for changes

- The factory's Python must stay **standard library only** (Playwright in
  `shot.py` is optional and loaded only when present) and run on Windows, macOS
  and Linux.
- Scripts are always run as `python factory/bin/<name>.py` from the target
  repository root, never by shebang.
- The interfaces in [CONTRACTS.md](../CONTRACTS.md) are fixed: change one side
  only together with the other, and update the document in the same change.
- `job.py` stays the only writer of `job.json`.
- Agent frontmatter in `.claude/agents/*.md` holds only `name`, `description`,
  `tools`, `model` (and `hooks` on the implementer).
- The installed version is in `template/factory/VERSION`; `install.py` prints it.

No formal coding standard or commit convention is defined in the repository.

## Local development

There is nothing to build. To try a change in a real project:

```bash
python install.py "/path/to/test-repo" --upgrade
```

Add `--prompts` if you changed agent or skill prompts. Restart `serve.py` and any
running runner in that project afterwards.

The dashboard page is read fresh on every request, so changes to
`dashboard/index.html` show up on reload; changes to `serve.py` need a restart.

Running `template/factory/bin/serve.py` straight from this package creates
runtime folders under `template/factory/`; they are already in `.gitignore`.

## Contributing

1. Clone the repository and create a branch for your change.
2. Make the change, keeping to the rules above.
3. Add or update tests and run the suite (see [Testing](testing.md)).
4. Open a pull request describing what changed and how you tested it.
