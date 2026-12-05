# AgentNexus 通信协议规范 (PROTOCOL v1.0)

本文档定义 AgentNexus 中心服务器、外部 Agent 与前端 SPA 之间的完整通信契约，涵盖鉴权机制、REST API、WebSocket 帧格式、HTTP Pull 兜底协议以及二进制文件传输流程。

## 1. 鉴权规范

- **Agent 密钥格式**：`an_live_<32-byte-urlsafe-token>`（例如 `an_live_9xK2...`）。
- **HTTP 请求鉴权**：在请求头携带 `X-Agent-Key: an_live_...`。鉴权失败或 Key 已吊销返回 HTTP `401 Unauthorized`。
- **WebSocket 建联鉴权**：通过查询参数 `/ws/agent?api_key=an_live_...` 或握手请求头 `X-Agent-Key` 传递。鉴权失败服务端关闭连接并返回关闭码 **`4001`**。

## 2. WebSocket 帧封装规范

所有 WebSocket 文本消息均为 UTF-8 JSON 对象：

```json
{
  "type": "<event_name>",
  "payload": {},
  "ts": 1733422451000
}
```

### 2.1 Agent 通道 (`/ws/agent`)

| 方向 | `type` | `payload` 字段说明 |
| :--- | :--- | :--- |
| Server → Agent | `server.welcome` | `{"key_id", "key_name", "protocol_version": "1.0"}` 建联成功确认 |
| Agent → Server | `agent.hello` | `{"name", "capabilities": {...}}` 上报 Agent 名称与能力声明 |
| Agent → Server | `ping` | `{}` 心跳保活，服务端刷新 `last_seen_at` |
| Server → Agent | `pong` | `{}` 心跳响应 |
| Server → Agent | `task.assign` | 下发新任务：`{"task_id", "session_id", "prompt", "input_attachments": [...], "extensions": {"mcp": [], "sandbox": [], "compute": []}, "timeout_sec", "created_at"}` |
| Server → Agent | `task.cancel` | `{"task_id"}` 通知 Agent 取消正在执行的任务 |
| Agent → Server | `task.token` | `{"task_id", "delta": "...", "seq": 1}` 流式文本增量 Token |
| Agent → Server | `task.status` | `{"task_id", "detail": "正在渲染图表..."}` 阶段性进度提示 |
| Agent → Server | `task.complete` | `{"task_id", "content": "...", "attachments": ["fil_..."]}` 任务完成与附件 ID 列表 |
| Agent → Server | `task.error` | `{"task_id", "error": "..."}` 任务执行异常上报 |

**WebSocket 自定义关闭码**：
- `4001`：Key 无效、已吊销或已删除；
- `4002`：同一 Key 在另一端建立了新的 WebSocket 连接，旧连接被替换关闭。

### 2.2 前端实时通道 (`/ws/client/{session_id}` & `/ws/client`)

| 通道 | `type` | `payload` 字段说明 |
| :--- | :--- | :--- |
| 会话通道 & 全局通道 | `task.status` | `{"task_id", "message_id", "status": "queued\|assigned\|cancelled"}` |
| 会话通道 & 全局通道 | `task.progress` | `{"task_id", "message_id", "detail": "..."}` |
| 会话通道 & 全局通道 | `task.token` | `{"task_id", "message_id", "delta": "...", "seq": 1}` |
| 会话通道 & 全局通道 | `task.complete` | `{"task_id", "message_id", "status": "completed", "content": "...", "attachments": [FileMeta...]}` |
| 会话通道 & 全局通道 | `task.error` | `{"task_id", "message_id", "status": "failed", "error": "..."}` |
| 全部客户端通道 | `agent.presence` | `{"key_id", "online": true\|false, "capabilities": {...}}` |

## 3. 二进制文件传输协议（数据面）

Agent 或前端均通过标准 `multipart/form-data` 上传文件，控制面仅传递 `file_id`：

1. **上传文件**：`POST /api/v1/files/upload`（字段名 `file`；Agent 调用时附带 `X-Agent-Key` 请求头）。
   - 返回 `201 Created` 及 `FileMeta` JSON（含 `id`, `original_name`, `mime_type`, `size_bytes`, `sha256`, `is_image`, `download_url`）。
   - 超出 `system_config.max_upload_mb` 返回 `413 Payload Too Large`。
2. **下载 / 内联预览**：`GET /api/v1/files/{file_id}/download?inline=true|false`
   - 响应头包含 `X-File-SHA256` 供调用方做端到端完整性校验；图片类型默认 `Content-Disposition: inline`，压缩包等默认 `attachment`。

## 4. Agent HTTP Pull 兜底协议

当 Agent 位于无法维持 WebSocket 长连接的网络环境（且服务端 `allow_http_pull = true`）时，可使用纯 HTTP 接口完成完整任务流转：

1. **拉取任务**：`GET /api/v1/agent/tasks/pull`（Header: `X-Agent-Key`）→ 返回 `{"task": <assign_payload> | null}`。
2. **上报流式 Token（可选）**：`POST /api/v1/agent/tasks/{task_id}/token`，Body: `{"delta": "...", "seq": 1}`。
3. **提交结果或错误**：`POST /api/v1/agent/tasks/{task_id}/complete`，Body: `{"content": "...", "attachments": ["fil_..."], "error": null}`。

## 5. 管理与业务 REST API 一览

| 分类 | 方法与路径 | 说明 |
| :--- | :--- | :--- |
| 健康检查 | `GET /api/v1/health` | 返回服务状态与版本 |
| Key 管理 | `GET/POST /api/v1/keys` | 列出 / 创建 Agent Key |
| Key 操作 | `POST /api/v1/keys/{id}/rotate`, `/revoke`, `DELETE /api/v1/keys/{id}` | 轮换、吊销、删除 Key |
| 会话管理 | `GET/POST /api/v1/sessions`, `GET/PATCH/DELETE /api/v1/sessions/{id}` | 会话 CRUD 与绑定 Key 切换 |
| 对话消息 | `GET/POST /api/v1/sessions/{id}/messages` | 查询历史消息 / 发送新消息并派发任务 |
| 任务管理 | `GET /api/v1/tasks`, `GET /api/v1/tasks/{id}`, `POST /api/v1/tasks/{id}/cancel` | 查询与取消任务 |
| 系统配置 | `GET/PUT /api/v1/config` | 读写中心服务器运行时配置 |
| 扩展管理 | `GET/POST /api/v1/extensions`, `PUT/DELETE /api/v1/extensions/{id}`, `POST /api/v1/extensions/{id}/test` | 注册、更新、删除与探测扩展 |


## 6. Local Bridge 本地 IPC 协议 (`examples/local_bridge.py`)

### 6.1 Daemon 本地 HTTP IPC（仅监听 `127.0.0.1:<local_port>`）

| 方法与路径 | 请求 / 响应说明 |
| :--- | :--- |
| `GET /local/health` | 返回本地桥接状态、活跃任务 ID 与 `inbox_dir` 路径 |
| `GET /local/tasks` | 列出当前挂起/处理中的本地任务 |
| `GET /local/tasks/next?timeout=60` | 阻塞等待下一条服务器任务，返回 `{"task": {...} \| null}`（含已下载附件的 `local_path`） |
| `POST /local/tasks/{task_id}/token` | Body `{"delta": "..."}`，转发为服务端 `task.token` |
| `POST /local/tasks/{task_id}/status` | Body `{"detail": "..."}`，转发为服务端 `task.status` |
| `POST /local/tasks/{task_id}/reply` | Body `{"content": "...", "files": ["/path/a.png"]}`，自动上传本地文件并发送 `task.complete` |
| `POST /local/tasks/{task_id}/error` | Body `{"error": "..."}`，转发为服务端 `task.error` |

### 6.2 Stdio JSONL 管道协议

- **Bridge → 本地 Agent (`stdout`)**：
  - `{"event": "bridge.ready", "server": "..."}`
  - `{"event": "task.assign", "task": {"task_id", "prompt", "input_attachments": [{"local_path", ...}], "extensions"}}`
  - `{"event": "task.replied", "task_id": "...", "uploaded_file_ids": [...]}`
- **本地 Agent → Bridge (`stdin`)**：
  - `{"cmd": "token", "task_id": "...", "delta": "..."}`
  - `{"cmd": "status", "task_id": "...", "detail": "..."}`
  - `{"cmd": "reply", "task_id": "...", "content": "...", "files": ["..."]}`
  - `{"cmd": "error", "task_id": "...", "error": "..."}`
