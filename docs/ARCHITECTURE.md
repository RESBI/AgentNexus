# AgentNexus 系统架构文档 (ARCHITECTURE)

本文档基于 AgentNexus 最终代码实现，详细阐述系统分层、核心类职责、数据模型、并发调度机制与安全边界。

## 1. 总体分层架构

AgentNexus 遵循**前后端完全分离**与**控制面/数据面解耦**两大架构原则，划分为五个核心层次：

1. **前端展示层 (`frontend/`)**：纯静态单页应用（React 18 + TypeScript + Vite + Tailwind CSS）。开发阶段通过 `vite.config.ts` 将 `/api` 与 `/ws` 代理至后端，生产环境可直接由 Nginx/CDN 托管并通过 `VITE_API_BASE` 指向任意中心服务器地址。
2. **API 网关与路由层 (`backend/app/routers/`)**：基于 FastAPI，暴露版本化 REST API（`/api/v1/*`）与三类 WebSocket 通道（`/ws/agent`、`/ws/client/{session_id}`、`/ws/client`）。所有输入输出通过 `backend/app/models.py` 的 Pydantic 模型校验（兼容 Pydantic v1 与 v2）。
3. **核心调度与状态层 (`backend/app/task_manager.py`)**：由 `TaskManager` 统筹三大内存结构与 SQLite 持久化状态：
   - `_agent_conns: dict[str, AgentConnection]`：维护每个在线 `key_id` 对应的 Agent WebSocket 连接、能力声明与心跳时间；
   - `_session_clients: dict[str, set[WebSocket]]`：维护订阅某个会话的前端 WebSocket 连接组，用于低延迟广播 `task.token`、`task.progress`、`task.complete`、`task.error`；
   - `_global_clients: set[WebSocket]`：维护全局订阅的前端连接，用于实时推送 `agent.presence`（在线/离线状态变更）。
4. **持久化与文件数据面 (`backend/app/db.py`, `backend/app/storage.py`)**：
   - `Database` 使用 Python 标准库 `sqlite3`（开启 `WAL` 模式与外键约束）+ `threading.RLock()` 保证线程安全；
   - `FileStorage` 负责二进制文件的安全落盘、流式分块读取（64KB chunk）、体积上限校验（实时读取 `system_config.max_upload_mb`）、文件名正则清洗（阻断目录遍历）及 SHA-256 摘要计算。
5. **三域扩展注册层 (`backend/app/extensions/`)**：通过 `ExtensionProvider` 抽象基类与 `ExtensionRegistry` 实现 MCP、Sandbox、Compute 三类扩展的统一校验、健康探测与任务上下文注入。

## 2. 应用装配与依赖注入

`backend/app/main.py` 中的 `create_app(custom_settings)` 采用工厂模式装配整个后端：

```text
Settings -> Database -> FileStorage
                     -> ExtensionRegistry (MCP / Sandbox / Compute)
                     -> TaskManager(db, storage, extensions)
                     -> AppContainer (挂载至 app.state.container)
```

该设计使得测试环境（`tests/conftest.py`）可以为每个测试用例独立注入隔离的临时 SQLite 文件与上传目录，零全局状态污染。

## 3. SQLite 数据表结构 (`backend/app/db.py`)

| 数据表 | 主键 | 索引 | 职责 |
| :--- | :--- | :--- | :--- |
| `agent_keys` | `id` | `key_hash (UNIQUE)` | Agent 密钥元数据、哈希值、状态（`active`/`revoked`）、允许扩展列表、能力 JSON 与最近心跳 |
| `sessions` | `id` | - | 对话会话标题、默认绑定 `agent_key_id`、会话级配置 |
| `messages` | `id` | `(session_id, created_at)` | 会话消息记录（`user`/`assistant`/`system`）、关联 `task_id`、附件 `file_id` 列表 |
| `tasks` | `id` | `(agent_key_id, status, created_at)` | 任务全生命周期记录、输入/输出文件列表、流式聚合文本、注入扩展上下文与错误信息 |
| `files` | `id` | `sha256` | 上传文件元信息（清洗后文件名、磁盘路径、MIME、字节数、SHA-256、上传者来源） |
| `system_config` | `key` | - | 运行时可编辑全局配置（超时、上传上限、默认 Key、HTTP Pull 开关等） |
| `extensions` | `id` | `kind` | MCP / Sandbox / Compute 扩展实例配置、启停状态与健康探测结果 |

## 4. 关键容错与安全设计

- **离线排队与上线补发**：当目标 `agent_key_id` 离线时，`create_and_dispatch_task()` 将任务写入 `queued` 状态；当对应 Agent 通过 `/ws/agent` 上线时，`register_agent()` 自动调用 `dispatch_queued_tasks_for_key()` 按 FIFO 顺序补发所有积压任务。
- **异常断连防丢单**：若 Agent 在任务处于 `assigned`（已下发但尚未回传流式输出或完成）时意外断开，`unregister_agent()` 自动将其状态重置为 `queued`，等待重连后重新派发。
- **单 Key 互踢机制**：同一 `key_id` 建立新 WebSocket 连接时，旧连接会被服务端主动以关闭码 `4002` 断开，避免同一身份双活抢单。
- **密钥安全**：密钥通过 `secrets.token_urlsafe(32)` 生成，加前缀 `an_live_`；服务端仅存储 `hashlib.sha256` 哈希并用 `hmac.compare_digest` 校验。吊销或轮换 Key 时，服务端立即调用 `disconnect_key()` 切断在线连接。


## 5. Local Bridge 本地代理桥接层 (`agent_sdk/agent_nexus_sdk/bridge.py`)

为支持将客户端直接交付给外部本地 Agent（如 CLI Coding Agent 或非 Python 智能体），`agent_nexus_sdk.bridge` 在 `AgentClient` 之上封装了两套进程间桥接实现：

- **`LocalBridgeDaemon`**：
  - 复用 `AgentClient` 与中心服务器维持 WebSocket 长连接与心跳；
  - 收到 `task.assign` 后自动下载用户上传的 `input_attachments` 到本地 `<workdir>/inbox/<task_id>/` 并落盘任务描述 JSON；
  - 内置零第三方依赖的异步 HTTP/1.1 本地 IPC 服务（仅绑定 `127.0.0.1:<local_port>`），提供 `/local/tasks/next` 长轮询阻塞等待与 `token`/`status`/`reply`/`error` 本地回传接口。
- **`run_stdio_bridge()`**：
  - 通过标准输入/输出（JSON Lines）与父进程双向通信，零本地端口占用，便于任意语言以子进程方式拉起。
