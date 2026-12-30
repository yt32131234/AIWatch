# AIWatch DSH Host 通知插件

这是一个**只运行在 DSH Host 侧**的 ESM Cordis 插件。它把 DeepSeek Harness 主会话的真实轮次生命周期压缩成 `start` / `done` 两条本地通知，POST 给已启用的 AIWatch 服务。它不读取、不转发提示词、模型回答、工具参数或错误详情。

## 目录

| 文件 | 作用 |
| --- | --- |
| [package.json](./package.json) | 包声明、ESM 入口与 `dsh.bundle.patch` 指向的 Cordis patch。 |
| [cordis.patch.yml](./cordis.patch.yml) | 插件条目骨架；`configPath` 应放在安装后的 profile 配置中，不要提交真实 token。 |
| [index.js](./index.js) | 仅 Host 的 `apply(ctx, config)`；注册并隔离 `session/event`，用 `ctx.effect` 清理 bridge。 |
| [bridge.js](./bridge.js) | 配置解析、轮次去重、有界发送队列、固定 loopback HTTP 传输。 |
| [config.example.json](./config.example.json) | 可直接复制修改的配置形状。 |

本目录没有构建步骤或 npm 依赖；运行需要带 `fetch`、`AbortController` 的 Node.js。已在 Node.js `v25.9.0` 上运行测试；未在其他 Node 版本上做兼容性测试。

## 安装前配置

`configPath` 指向 **AIWatch 自己的** `config.json`，不是本插件的 `config.example.json`。默认位置是：

```text
%LOCALAPPDATA%\AIWatch2\config.json
```

请把 `config.example.json` 和其中的 `configPath` 改成你机器上的绝对路径，再通过 DSH 的插件配置写入实际 profile：

```json
{
  "enabled": true,
  "configPath": "C:\\Users\\your-user\\AppData\\Local\\AIWatch2\\config.json",
  "agentId": "dsh-main",
  "timeoutMs": 1200
}
```

- `enabled`：缺省为 `true`；显式为 `false` 时不注册、不发送、不读 AIWatch 配置。
- `configPath`：必填，AIWatch 配置文件的绝对路径。**没有默认路径**；省略或空白时通知保持关闭并给出一条限频提示。`cordis.patch.yml` 里只是示例占位路径，安装时必须替换。
- `agentId`：缺省 `dsh-main`；必须与 AIWatch 的 `agents[].id` 一致，不能含空白或超过 64 字符，并在 AIWatch 中保持启用。
- `connectionPath`：可选，仅在 `signal.token` 为加密值或无法使用时指定独立连接文件；默认读取 `configPath` 同目录的 `plugin.json`。
- `timeoutMs`：每次 HTTP 尝试的超时，缺省 `1200` 毫秒；合法范围 1–60000。
- `maxQueue`：可选，待发送条目（包含 `start` 与 `done`，不只是轮次数）上限，缺省 `64`；合法范围 1–1024。满时丢弃最旧的一个完整待发轮次并限频警告。

安装方式、bundle patch 的具体启用键名和 profile 路径以你正在使用的 DSH 版本为准。更新插件配置后通常需要重启 DSH，或停用再启用该插件。

## 配置读取与 token

bridge 每次从 `configPath` 重新解析下列信息；成功后只缓存 1 秒，失败不缓存。它只返回内存中的连接对象，从不把 token 输出到日志。

1. 读取 `config.json`（容忍 UTF-8 BOM）。要求存在可解析的 `signal` 对象。
2. `signal.http_enabled` 必须为布尔值 `true`；显式 `false` 立即关闭，即使同时遗留了 `plugin.json`。
3. `signal.port` 必须是 1–65535 的整数。
4. token 优先取 `signal.token`（裸明文，或带 `plain:` 前缀的明文）；不接受 `dpapi:` 密文。
5. 如果 `signal.token` 是密文或缺失，可在同一个 `config.json` 的 `signal.plugin_token` 提供**独立**明文连接 token；端口仍取 `signal.port`。
6. 再否则读独立连接文件：`connectionPath`，缺省为 `configPath` 同目录的 `plugin.json`，形如 `{ "http_enabled": true, "port": 17870, "token": "<plaintext>" }`。若省略 `port`，可沿用 AIWatch 配置 `signal.port`；是否启用仍受 AIWatch `signal.http_enabled` 约束。若 AIWatch 使用加密 token，应让 AIWatch 一并保存/轮换这个独立明文连接 token；本插件无法解开 DPAPI。
7. 若 AIWatch 配置里有 `agents`，指定的 `agentId` 必须存在且没有被 `enabled: false` 禁用；`agents` 存在但不是数组则失败关闭。

不要把真实 `config.json`、`plugin.json` 或 token 放入本目录、测试夹具、日志、报告或版本控制。`config.example.json` 和 `cordis.patch.yml` 中的路径只是占位示例，不含任何密钥。

## 生命周期契约

入口导出 `name = 'aiwatch-dsh'` 和 Host-only `apply(ctx, config)`。`apply` 调用 `ctx.on('session/event', ...)`；每一轮轮次号来自真实 `turn/start` 或 `turn/end` 的 `event.data.turn`，会话 ID 来自事件的 `session.id`。只接受主会话/普通会话：`origin === 'subagent'`、任何未知 `origin`、或 `delegationDepth > 0` 的会话被忽略。`side` / `rewind` 且非子代理深度不会被误当作子代理过滤。

- `turn/start`：记录该会话最新轮次并入队 `start`。
- `turn/end` 且 `reason.kind === 'completed'`：仅在这是当前最新且尚未终态的轮次时入队 **一次** `done`；同一轮重复的 `completed` 被去重。若插件在本轮中途才接入，真实 `completed` 仍能产生一次 `done`。
- `turn/end` 的 `aborted`、`error`、`interrupted`、`blocked`、`max-tokens`、`forked` 以及任何未知/缺失 reason：只关闭当前轮次，不入队 `done`。取消或错误之前已入队的当前轮 `start` 若还没发出，会因轮次已关闭而失效。
- 旧轮事件、重复 start/done、上一轮成功后才迟到的完成、未来或非法轮次号不会产生新的通知或把已完成轮次改回可通知状态。
- 同一会话只保留最新轮次；最新 `start` 在成功结束时仍可在队列中排在 `done` 前。新轮开始或关闭会清除该会话更旧轮次的待发条目。

这里的“成功”是 DSH 的 `turn/end.reason.kind === 'completed'`，不是“没有抛错”，也不是整段 DSH 会话或进程结束。`max-tokens` 的完成不会被误报为成功。不同 DSH 版本的事件结构可能变化，升级后请重新运行契约测试。

## 传输、payload 与离线行为

唯一被允许的请求是：

```http
POST http://127.0.0.1:<port>/event
Authorization: Bearer <token>
Content-Type: application/json
```

`fetch` 明确设置 `redirect: 'error'`，不使用任何其他 URL、代理参数或 HTTP 方法。载荷只有以下六个字段，`session_id` 额外加 `dsh:` 命名空间：

```json
{
  "source": "dsh_plugin",
  "agent_id": "dsh-main",
  "kind": "done",
  "session_id": "dsh:<真实 session.id>",
  "turn_id": "<String(number)>",
  "summary": "DeepSeek Harness 本轮任务已完成"
}
```

`start` 的 `summary` 是空字符串 `""`；没有其他载荷变体。提示词、回答、工具内容、文件内容、模型错误消息和 token 永远不会被序列化到 payload。`session_id` 本身是 DSH 的标识符，可能属于本地运行元数据，不应把通知日志当作公开内容分享。

可靠性与隔离：

- 单次 HTTP 尝试有 `timeoutMs` 的真实 `AbortController` 超时；超时定时器 `unref()`。
- 超时、连接错误或 HTTP 408/429/5xx：仅对同一条目自动再尝试 **一次**（总共最多 2 次尝试），没有循环重试。
- HTTP 401/403 等不可重试失败：不重试。任一最终失败后清空当前突发队列；新的 DSH 事件到来时才重新读取配置并尝试，AIWatch 恢复后不会在后台重放过期积压。
- HTTP 2xx 视为接收成功，不解析响应正文；不对消息做端到端持久确认，所以 AIWatch 在“接收后但在持久化前”崩溃仍是投递语义上的边界。
- 配置缺失、损坏、关闭、token 不可用、AIWatch 离线、超时、日志失败以及事件处理异常都被捕获；不会向 DSH 事件总线抛出异步拒绝，不阻塞 DSH。诊断只包含固定中文提示与数字状态码，不含底层异常文本或密钥。
- `apply` 的 `ctx.effect` 在卸载时调用幂等 `dispose()`：清空队列、轮次表、日志冷却表、连接缓存，并中止进行中的 HTTP 请求。已卸载 bridge 的后续迟到事件和 HTTP 完成不会再排入新请求。

## 安装建议

1. 在隔离的测试 profile 中验证后再启用，不要直接改写正在使用的 DSH 安装或 profile。
2. 插件配置至少设置 `configPath`；建议保留 `enabled: true`、`agentId: "dsh-main"`、`timeoutMs: 1200`。**不要把端口做成插件常量**：让插件从 AIWatch 配置读取，`maxQueue` 可保持缺省 64。
3. 联调时先确认 DSH 主窗口是普通会话，AIWatch 已启用 `signal.http_enabled` 且其 `dsh-main` agent 未被禁用；观察真实主会话完成一次后只有一条 `done`，并检查 AIWatch 日志中的 `source=dsh_plugin`。
4. 插件只负责“一轮任务完成”的辅助提醒；它不替代 DSH 自身状态、不做审批/拦截，也不推断工具权限或项目正确性。当前异步、有界队列、进程内去重和最多一次重试的设计不提供消息必达保证。

## 测试

在 `aiwatch-v2` 目录运行（仅 Node 内置模块，无需安装依赖）：

```powershell
node --test .\tests\dsh\bridge.test.mjs .\tests\dsh\lifecycle.test.mjs
```

测试使用真实 loopback HTTP 服务器和真实加载的 `apply`，`ctx` 是模拟的最小事件/生命周期宿主。`bridge.test.mjs` 覆盖真实配置读取、明文/加密回退、真实载荷、重试/超时/鉴权失败、队列和 dispose；`lifecycle.test.mjs` 覆盖真实 `session/event` 注册、成功恰好一次、旧轮/重复抑制、所有非成功终态、主/子代理区分、离线与卸载清理、提示词不外发。它们是本地组件/契约测试，**不是**针对运行中 DSH 安装的端到端验证。

项目发布前在 Node.js `v25.9.0` 上的实际结果为 **16 tests / 16 pass / 0 fail**。测试中的固定 `HTTP 503`、超时、`queue_overflow` 和注入 handler 错误警告是预期的故障注入日志，不代表测试失败。

## 已知边界与未解决风险

- **DSH 版本差异**：仓库内的自动化测试使用模拟的最小 Cordis 宿主，不保证每个 DSH 版本都按同样方式加载 bundle patch；请在目标 DSH 版本中做一次真实主会话联调。
- **Token 加密模式没有解密能力**：插件支持 `signal.token` 的裸明文/`plain:`、`signal.plugin_token` 及独立 `plugin.json` 连通文件。若实际 AIWatch 只存 DPAPI 密文且没有独立连接 token，插件会失败关闭而不是发送密文；需要 AIWatch 或主代理提供已授权的连接文件。
- **API 可扩展**：本机安装的 `TurnEndReasonMap` 当前没有外部合并扩展，但类型注释明确允许插件扩展；本实现采取保守白名单，只将 `completed` 报为成功，任何未来新增成功类变体都需审视契约后显式更新，绝不会自动当成 done。
- **进程内状态**：去重、最新轮次和未发送队列只在内存中；DSH 重启、同一会话并行多窗口或 AIWatch 接收后落盘前崩溃不提供跨进程 exactly-once 保证。通知是尽力而为，不是事务性任务账本。
- **尚无真实网络命名空间隔离测试**：代码层将 URL 限定为 `http://127.0.0.1:<配置端口>/event`、无重定向，但测试验证的是本机 loopback，不是对恶意运行环境的系统级出站防火墙证明。
