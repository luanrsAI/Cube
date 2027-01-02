# Cube v1.0.0 · 工作台与执行接口 / Studio and runner specification

Cube exposes the same locked, atomically replaced JSON store to the CLI and the HTTP service. The four cores are Hub (planning and acceptance), Executor (Codex), Advisor (review) and Scout (research). Scout has two channels with independent accounting.

## Dispatch contract

`POST /api/tasks` takes a nonblank `brief` and a target. `role` takes precedence over `exec`. A record-only request is the default. Only a JSON boolean `run: true` from loopback launches a web worker. The CLI equivalent is `cube dispatch --exec TARGET --run`. Add `--wait` to wait for a result. The web form starts with Run unchecked.

| Web role | CLI target | Options and behavior |
| --- | --- | --- |
| `executor` | `--exec codex` | Optional `--workspace` directory, default current working directory. The web default is the server working directory. |
| `scout` | `--exec grok` | xAI Responses API with X and web search. Web runs use `rt`. CLI supports `--kind rt`, `fc` or `gate`. |
| `grok-bot` | `--exec grok-bot` | Require `--tier t1` (只读直跑, read-only) or `--tier t2` (拟稿待确认, draft for confirmation). Store as `role=scout` with `exec=grok-bot` and the selected tier. |

The limit is **6144 UTF-8 bytes** before the automatic four-section wrapper. For example, 2048 repetitions of `界` fit exactly. One more ASCII byte fails. The browser counts encoded bytes. The CLI accepts a positional brief, `--brief-file PATH` or `--stdin`, mutually exclusive. A lone `--spec PATH` reads that file. With a brief source, it appends two newlines and `Spec: PATH` before validation. Files use UTF-8 with optional BOM. An ordered scope, boundaries, execution and evidence brief passes through unchanged.

Codex receives the contract on standard input with `--effort high`. Execution bypasses approvals and sandboxing and skips the Git repository check. Use a trusted, isolated workspace. `--timeout` must be positive and defaults to 600 seconds. A timeout preserves partial output in the run log and returns code 124 with a rework receipt. The xAI HTTP request has its own 120-second timeout.

## Scout channels and cache

**API Scout** counts local API attempts under `cores.scout.weekly_calls` against `weekly_limit` (default 100). A cache hit returns the card before a task or worker is created. The default week starts Wednesday at 00:00 UTC. A manual anchor starts seven-day cycles instead. A 429 or explicit quota error trips the API fuse. `--manual-gate` permits a gate request through the fuse.

- `rt` and `fc` match by kind and `query_key`, the SHA-256 digest of the case-folded brief with whitespace trimmed and runs collapsed to one space. A different query misses even within the same kind.
- `gate` matches by event ID and requires `--event-id`. All cards must be observed and unexpired. Additional age caps are 12 hours for `rt` and 72 hours for `fc`.
- On a miss with expired matches, prompt for changes since the latest matching observation. `--fresh` skips the cache and this incremental refresh hint. Only validated cards enter shared state. The compact incoming JSON card limit remains 2048 bytes with dated HTTP(S) sources.

**Grok Bot** uses the SharedBrain `_tools/write_helper.py` and the bridge `bridge_send.py --stdin`. Configure their roots with `CUBE_SHAREDBRAIN_DIR` and `CUBE_BRIDGE_DIR`. The runner writes `handoff/to-grok/task-ID.md` and signals its ID, path and tier. T2 cards include `action: human_confirm` to request confirmation. The marker does not grant approval. The desktop agent enforces read-only work and human approval.

A state read reconciles `handoff/to-agy/task-ID.md`. A `draft` reply moves a dispatched task to `awaiting_confirm`. A `done` reply completes a dispatched or awaiting task. A wait timeout leaves the dispatch pending for later reconciliation. A helper failure requests rework. Desktop work never increments API calls.

## Quota display and calibration

`GET /api/state?demo=0&lang=zh` supplies live readings. `lang=en` selects English event labels. The Studio, fullscreen stage (`/cube`) and widget (`/widget`) read bridge status from `cores.scout.desktop_bot.bridge`. Unknown readings display a dash. Percentages express remaining quota.

| Reading | Studio display |
| --- | --- |
| Hub, Executor, Advisor | Separate `5h_pct` and `weekly_pct` with their own reset times. Advisor uses `gate_budget.remaining` and `limit` when sessions are unavailable. |
| Scout API | Weekly percentage, calls/limit, API reset, cache count and fuse status. No short-window quota. |
| `desktop_bot` | Personal `weekly_pct` and `weekly_reset_at` in browser local time. Bridge shows `used_1h/hourly_limit` and `used_24h/daily_limit` over rolling windows. |

Each window expires independently. Without a newer sample the window becomes 100% ready and its timer clears. Render `已重置 · 待激活` / `Reset · Ready` for `window_state=ready` on the primary window and honor `5h_window_state` and `weekly_window_state` individually. New activity supplies the next active reading. Before the prior deadline, an increase of at least five percentage points between provider readings signals an early reset. A newer early reset can clear the affected manual percentage, reset timing and fuse. Desktop readings cannot clear an API fuse.

The quota button sends only `{"core":"scout","reset_now":true}` to `POST /api/calibrate` and reloads state immediately. CLI equivalent: `cube calibrate --core scout --reset-now`. Supported IDs are `hub`, `executor`, `advisor` and `scout`. This clears that core’s local calibration and fuse and stores a reset anchor. Scout affects API accounting only. The stage Reset button restores the camera and filter. Demo and Simulate do not write through the UI.

## Review and acceptance

- The Advisor gate types are `project_kickoff_plan`, `event_plan`, `major_plan_fork`, `visual_or_tone`, `rework_arbitration` and `release_review`. Reserve once per event/type, up to four in a rolling five hours with known live or calibrated quota, otherwise three. `--override` bypasses duplicate and budget checks and still consumes a slot. The full B+ prompt must fit 3072 bytes.
- `POST /api/tasks/ID/action` supports completion, cancellation and rework from `dispatched` or `awaiting_confirm`. The latter has a visible badge and remains in the Active filter. Completing the record does not send an approval to the desktop bridge.
- A completed task can be verified, returned or cancelled. Three reworks are allowed. Each further rework requires explicit JSON `"override":true`. Completing a rework clears previous evidence. Verification requires a nonblank receipt and an existing local `log_file`. Verified and cancelled tasks are terminal.

## Delivery checks

Run `python -m unittest discover -s tests -v` with Git, Node.js, playwright-core and Chromium available. Build a wheel and check that `web/*` and `templates/*` are included alongside `cube`. Serve only on trusted interfaces. The service has Host and origin checks but no authentication. Keep local state, logs, screenshots and credentials out of Git. Check HTTP 200 on `/` and `/api/state` and visually inspect Chinese and English Studio layouts under a hard timeout.
