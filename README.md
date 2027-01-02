# Cube · 四核协同工作台
## 4-Core Multi-Agent Studio · v1.0.0

Cube 把派单、情报、审查和验收放在同一个本地工作台。Python 3.11+ 标准库提供服务，浏览器绘制 4D Hopf 流形。
Cube tracks contracts, research, review and acceptance in one local studio. It uses Python 3.11+ with no runtime dependencies and renders a 4D Hopf manifold in the browser.

### 一句话接入 / Paste a setup prompt

**Antigravity**
请将 https://github.com/luanrsAI/Cube 克隆到新目录，检查 Python 3.11+，阅读 README 与 templates，作为 Hub 按四核规则规划和验收，运行 python -m cube init 与测试，启动本机服务并验证首页和 /api/state，默认只登记合约。

**Codex**
Clone https://github.com/luanrsAI/Cube into a new directory, check Python 3.11+, read README and templates, adopt the Executor role, run python -m cube init and the tests, start the loopback server, verify / and /api/state, and leave background execution off.

### 快速开始与 CLI 速查 / Quick start and CLI reference

```sh
git clone https://github.com/luanrsAI/Cube
cd Cube
python -m cube init
python -m unittest discover -s tests -v
python -m cube status --json
python -m cube dispatch --exec codex "Check the startup path"
python -m cube gate --event-id e1 --gate release_review --reason "Review the interface"
python -m cube serve
```

在项目根目录运行。仓库扫描测试需要 Git，前端测试使用 Node.js 22.12+。For browser integration tests, install `playwright-core` in a Node module search path and its matching Chromium (`npx playwright-core install chromium`). If using global npm modules, set `NODE_PATH` to the output of `npm root -g`. These are test tools only.

默认服务地址为 `http://127.0.0.1:8765/api/state`。可用 `--host` 和 `--port` 调整。服务没有身份验证，请仅在可信本机使用。默认派单只创建记录。通过接口提交完成回执后运行 `python -m cube verify --task-id ID`。

Run from the repository root. The repository scan requires Git. The unauthenticated service defaults to `http://127.0.0.1:8765/api/state`. Keep it on a trusted local machine. Use `--host` and `--port` to change the address. Dispatch creates a record by default. After a completion receipt, use `python -m cube verify --task-id ID`.

`--data-dir PATH` 放在子命令前，优先于 `CUBE_DATA`，默认使用项目根目录下的 `data/`。参见 [任务简报](templates/TASK_BRIEF.md)、[审查回执](templates/OPUS_REPLY_TEMPLATE.md) 和 [v1.0.0 规格](spec.md)。

### 派单与执行 / Dispatch and execution

默认只登记。`--run` 启动后台执行，配合 `--wait` 同步等待结果。简报最多 **6144 UTF-8 字节**，按输入计量。Choose one source (positional brief, `--brief-file` or `--stdin`). A standalone `--spec` reads the file as the brief. With another source, it appends a `Spec: PATH` reference, including the separator and path in the 6144-byte budget.

```sh
python -m cube dispatch --exec codex --brief-file templates/TASK_BRIEF.md
python -m cube dispatch --exec codex --spec templates/TASK_BRIEF.md
echo "Review the release" | python -m cube dispatch --exec codex --stdin --spec spec.md
python -m cube dispatch --exec grok --kind rt "Check release dates"
python -m cube dispatch --exec grok-bot --tier t1 "Read the changelog"
python -m cube dispatch --exec grok-bot --tier t2 "Draft a release announcement"
```

以下命令会执行外部工具。Run only with trusted inputs and a suitable workspace.

```sh
python -m cube dispatch --exec codex --workspace . --timeout 600 --run --wait "Run unit tests"
python -m cube dispatch --exec grok --kind gate --event-id e1 --run --wait "Find release notes"
python -m cube dispatch --exec grok-bot --tier t2 --run --wait "Draft release notes"
```

- **Executor · Codex** runs at high reasoning effort, **without approval prompts or sandboxing**. Use an externally isolated workspace. `--timeout` defaults to 600 seconds. A timeout records exit 124 and requests rework. Output goes to `runs/RUN-XXXXXXXX.log` under the data directory.
- **Scout API · `--exec grok`** 使用 `XAI_API_KEY`。实时卡与预测卡按类型和规范化查询匹配，关口卡按事件编号匹配。A cache hit avoids sending the brief to xAI. On expiry, Cube requests changes since the latest matching observation. `--fresh` skips reuse and the incremental hint. `--manual-gate` bypasses the fuse only for `--kind gate`, which requires `--event-id`.
- **Grok Bot · `--exec grok-bot --tier t1|t2`** 走桌面桥接，T1 只读直跑，T2 拟稿待确认。Set `CUBE_SHAREDBRAIN_DIR` and `CUBE_BRIDGE_DIR` if the helper and bridge use custom locations. Tier instructions travel with the handoff. A draft appears as `awaiting_confirm` until completed, returned for rework or cancelled. Desktop work has separate personal weekly quota and bridge limits.

### 额度重置 / Quota resets

短窗和周窗独立滚动。到期且没有更新读数时显示「已重置 · 待激活」。若重置前剩余额度回升至少 5 个百分点，Cube 会识别提前重置。Use the card’s **Reset** button or `cube calibrate --core scout --reset-now` to mark a local reset. This clears local overrides and the fuse and shows **Reset · Ready** until newer activity. It does not replenish provider quota. Scout calibration affects only the API. Grok Bot shows its personal reset in local time.

### 界面使用说明 / Web Studio User Guide

打开 [工作台](http://127.0.0.1:8765/)，按 **?** 查看可直接打开表单的说明。Open the Studio and press **?** to launch a workflow from the Guide.

| 面板 / Panel | 操作 | How to use it |
| --- | --- | --- |
| 顶栏 / Header | 点击实盘标记切换只读演示，可切换中英文、主题或进入全屏。 | Switch Live to read-only Demo, change language or theme, or open the fullscreen stage at `/cube`. Bridge shows the optional watcher status. |
| 四核流形 / 4D Manifold | 拖动旋转，滚轮缩放，点击核心标签筛选。复位清除视角与核心筛选，暂停可冻结动画。 | Drag to rotate, wheel to zoom, click a label to filter. Reset restores the view and clears focus. Pause freezes motion. Simulate plays Scout → Hub → Advisor → Executor → Hub in this tab without writing data. |
| 配额卡 / Quotas | Hub 规划与验收，Executor 执行，Advisor 把关，Scout 侦察。点击筛选，再点取消。校准可手动修改或恢复自动探测。 | Hub plans and verifies, Executor implements, Advisor reviews and Scout researches. Click a card to filter, again to clear. Hub shows all tasks. Cards show remaining short and weekly quota, resets when available, and sessions or gate capacity. Scout separates API calls, limit and cache from Grok Bot weekly quota and bridge activity over 1h and 24h. Calibrate adjusts local readings. |
| 合约任务 / Contracts | 按状态或关键词筛选。点击标题查看完整合约、动态和回执，完成后验收或返工。 | Search or filter by status. Open a row for the full contract and receipt. Choose Complete with evidence, then Verify or Rework with notes. Complete reworked tasks again before verification. Cancel closes an unresolved task. |
| 实时动态 / Activity | 协同流列出时间、方向与状态。切换到情报卡，展开查看来源。 | Stream lists recent handoffs and timestamps. Switch to Intel and expand a card to inspect its sources and expiry. |
| 规则与接入 / Blueprint | 复制接入指令或 B+ 模板，查看路由、说明与局域网地址。 | Copy the setup prompt or B+ template, inspect routing and guide notes, or check LAN addresses. |
| 快捷工具 / Commands | ⌘K 或 Ctrl K 打开校准、刷新、轮询和小窗。N 发起，/ 搜索，Esc 关闭。 | ⌘K or Ctrl K opens calibration, refresh, telemetry polling and the `/widget` quota and recent-task view. N opens Dispatch, / searches and Esc closes dialogs. |

#### + 发起 / + Dispatch

1. **派单 / Contract** — 选择 Codex、Scout API 或 Grok Bot，填写范围、边界、步骤与验收证据。上限 6144 字节，默认只登记。Pick T1 (read-only) or T2 (draft for confirmation) for Grok Bot. The live UTF-8 counter blocks oversize briefs. Check Run on loopback to start a worker. Codex accepts an optional workspace and defaults to the server working directory.
2. **侦察 / Intel** — 填写 JSON 摘要、采集与失效时间、来源链接和日期。Submit up to 2 KB of JSON with observation and expiry timestamps and dated HTTP(S) sources. `intel_ingest` validates and screens for injection before archiving. Inspect the result in Activity.
3. **关口 / Gate** — 选择关口类型，填写事件编号和原因。每滚动 5 小时最多 4 次，额度未知时 3 次。复制 B+ 四点简报到 Claude Opus 空白对话。Select the review type, event ID and reason. Each reservation uses one Advisor slot. Paste the returned B+ prompt into a fresh chat for review.
4. **决策 / Decision** — 登记待拍板事项，在置顶栏批准、暂缓或拒绝。Enter the decision title. Approve or reject it in the pinned banner, or defer it to keep it visible.

### 安全与独立实现 / Security and clean-room design

服务默认绑定回环地址，无登录验证。仅在可信网络内使用，禁止公网暴露。Codex 运行时不询问批准且不启用沙箱。标题隐藏本机用户目录，完整合约仍含原文。
The server checks Host, requires matching browser origins when supplied and blocks cross-site POSTs. Responses set CSP, nosniff and SAMEORIGIN. These guards provide no authentication. LAN clients can read and write records. Web runner launches require a loopback peer and explicit JSON `"run": true`. Keep the service off public networks and avoid forwarding it through a proxy.

界面、模板、校验与本地存储均随源码提供。外部工具按需接入，私有数据不入库。
The UI uses local assets. The CLI and HTTP service share a locked JSON store with atomic writes. Optional probes read usage metadata and bounded local session tails. Runner logs and rejected cards stay outside Git. The repository test scans source paths and contents for excluded identifiers.

### 接口 / API

GET `/api/state?demo=0&lang=zh` 返回四核状态和最近 500 条协同事件。Use `demo=1` for isolated sample data and `lang=en` for English event labels. POST requests use `Content-Type: application/json`.

| POST | JSON 示例 / Example | 用途 / Effect |
| --- | --- | --- |
| `/api/tasks` | `{"role":"executor","brief":"Run checks"}` | 创建四段合约 / Create a four-part contract from a brief up to 6144 bytes |
| `/api/tasks` | `{"role":"grok-bot","tier":"t2","brief":"Draft a summary","run":false}` | 登记桌面任务 / Record a desktop task |
| `/api/tasks/ID/action` | `{"action":"complete","receipt":"Tests passed","log_file":"checks.log"}` | 回执 / complete, verify, rework, cancel |
| `/api/decisions` | `{"title":"Ship?"}` or `{"id":"ID","action":"approve"}` | 决策 / approve, defer, reject |
| `/api/gates` | `{"event_id":"e1","gate":"release_review","reason":"Check impact"}` | 预留审查 / Reserve a gate and return a B+ prompt |
| `/api/scout` | `{"kind":"rt","observed_at":"2026-12-29T10:00:00Z","expires_at":"2026-12-29T22:00:00Z","sources":[{"url":"https://example.org","date":"2026-12-29"}]}` | 情报校验 / Validate and ingest |
| `/api/scout` | `{"kind":"bridge_sync","from_core":"hub"}` | 仅记录方向 / Record direction only, from hub or scout |
| `/api/calibrate` | `{"core":"advisor","5h_pct":60,"weekly_pct":9,"reset_hours":2,"fused":false}` | 校准 / Override individual fields, clear with null |
| `/api/calibrate` | `{"core":"scout","reset_now":true}` | 仅标记 API 重置 / Mark the local API window reset |
| `/api/simulate` | `{}` | 兼容接口，写入四条事件 / Legacy API writes four simulated links. The UI plays locally |
| `/api/polling` | `{"enabled":false}` | 暂停探测 / Pause telemetry refresh |

### 数据与限额 / Data and limits

- 状态保存在 `data/state.json`，可通过 `CUBE_DATA` 指定目录。任务和情报以明文保存，请勿提交密钥。State is plain JSON in the configured data directory. Keep secrets out of briefs and cards.
- Advisor 滚动 5 小时最多 4 次，`--override` 允许超额且保留记录。Choose one of the six `gate_types` in `/api/state`. The four-point B+ prompt is limited to 3072 UTF-8 bytes. Overrides consume budget. The limit is three if Advisor quota is unknown.
- 返工最多三轮。第四轮起必须在任务操作中显式传 `"override":true`。Verification requires a nonblank receipt and an existing `log_file`. Completing a rework clears old evidence, so provide fresh evidence.
- 情报卡按紧凑 UTF-8 JSON 计量，最大 2048 字节。注入过滤是启发式检查。Treat all cards as untrusted. Cache lifetime is capped at 12h for rt and 72h for fc. Gate cards follow their expiry.
- 本地状态和额度分别缓存 5 秒和 60 秒，未知额度显示为 null。Sessions use a 15-minute modification window. Only quota fields are retained from session tails. The optional watcher is read only and considered stale after 120 seconds.
- Scout 统计本工具执行的调用，每周三 UTC 零点重置。仅明确的限额错误或手动校准触发熔断。Scout counts local runner attempts, resets Wednesday at 00:00 UTC by default (seven-day cycles from a manual reset anchor) and trips on a reported 429 or quota error. Cards and simulations do not count as calls.

MIT © 2026 alien (luanrsAI)
