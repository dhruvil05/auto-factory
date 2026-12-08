# Dashboard API

`serve.py` exposes a small JSON API used by the dashboard page. It is meant for
the dashboard itself and for local scripting; it is not a public service. Exact
response shapes are in [CONTRACTS.md](../CONTRACTS.md#dashboard-api-servepy-127001-only).

## Authentication

The server binds to `127.0.0.1` only. Every `/api/` request needs:

- the header `X-Factory-Token: <token>`, where the token is the one `serve.py`
  printed in its link (`http://127.0.0.1:<port>/#token=<token>`). A new token is
  generated each time `serve.py` starts;
- a `Host` header of `127.0.0.1:<port>` or `localhost:<port>`.

POST bodies must be JSON objects sent with `Content-Type: application/json`
(at most 1 MB).

## Endpoints

| Method | Path | Body | Purpose |
|---|---|---|---|
| `GET` | `/` | | The dashboard page |
| `GET` | `/api/state` | | Project, config, all jobs, jobs that can't be read (`broken_jobs`), slots, preflight, runner, recent alerts |
| `GET` | `/api/jobs/<id>` | | One job, its files, and any running agents |
| `GET` | `/api/jobs/<id>/file?path=<p>` | | A file inside the job folder: text as `{path, content}`, images as bytes |
| `POST` | `/api/jobs/<id>/feedback` | `{text}` | Send feedback to a waiting job |
| `POST` | `/api/jobs/<id>/reject` | `{text}` | Reject a job with a reason |
| `POST` | `/api/jobs/<id>/control` | `{action}` | `pause`, `stop`, `resume`, `retry` or `run-now` (don't wait for cheaper hours) one job |
| `POST` | `/api/config` | `{config}` | Validate and save settings |
| `GET` | `/api/config/history` | | Previous settings files |
| `GET` | `/api/config/diff` | | Uncommitted `git diff` of `factory/config.json` |
| `POST` | `/api/pause` | `{paused}` | Pause or allow new work for the whole factory |
| `GET` | `/api/preflight` | | Status and result of **Test on main** |
| `POST` | `/api/preflight` | | Start **Test on main** |
| `GET` | `/api/runner` | | Runner status and the last 200 lines of `runner.log` |
| `POST` | `/api/runner` | `{action}` | `start`, `stop` or `stop-now` |
| `GET` | `/api/alerts` | | Alert events and whether a webhook is set (never the full address) |
| `POST` | `/api/alerts` | `{events, webhook?}` | Save alert settings (omit `webhook` to keep it, `""` to remove it) |
| `POST` | `/api/alerts/test` | | Send a test alert to the webhook |
| `GET` | `/api/prices/search?q=<model>[&refresh=1]` | | Search the public price lists: `{results: [{source, list, id, name, provider, input, cache_read?, output, schedule?, price}], lists, errors}` |
| `GET` | `/api/prices/lookup?source=<list>:<id>[&refresh=1]` | | One list entry, and the same as a saved price (for **Refresh prices**) |
| `POST` | `/api/prices/reprice` | `{}` | Estimate every past run again with the saved prices (for **Reprice past jobs**): `{message, jobs}` |

`<id>` is a job id such as `045-add-a-priority-column`. Feedback and reject text
must be non-empty and at most 20,000 characters.

## Examples

Read the board state:

```bash
curl -s -H "X-Factory-Token: <token>" http://127.0.0.1:8000/api/state
```

Pause one job after its current step:

```bash
curl -s -X POST \
  -H "X-Factory-Token: <token>" \
  -H "Content-Type: application/json" \
  -d '{"action": "pause"}' \
  http://127.0.0.1:8000/api/jobs/045-add-a-priority-column/control
```

On success it answers `200` with `{job, message}`: the job's updated `job.json`
and a one-line message from `job.py`.

## Errors

Errors are JSON, usually `{"error": "<message>"}`.

| Status | When |
|---|---|
| `400` | Bad body or action; for `POST /api/config`, `{"errors": [...]}` lists validation errors |
| `401` | Missing or wrong token |
| `403` | Wrong `Host` header |
| `404` | Unknown job, file or path |
| `409` | Conflict: settings saved while a job is in the gate or merging, a runner already running or not running, a job action that does not apply, no webhook set |
| `413` | A job file too large to show (over 2 MB) |
| `502` | The webhook did not accept the test alert |
| `500` | Unexpected error, reported as `{"error": "<type>: <message>"}` |
