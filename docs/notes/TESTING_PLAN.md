# AgentNexus 阶段性测试规划与验收清单 (Testing Plan)

> 本文档规划 AgentNexus 各阶段的测试策略、测试用例矩阵与发布前回归验收标准。

## 1. 测试金字塔与分层策略

| 测试层级 | 覆盖范围 | 工具 | 执行时机 |
| :--- | :--- | :--- | :--- |
| **L1 单元测试 (Unit)** | Key 哈希/校验、文件存储 SHA-256、任务状态机转换、配置序列化、扩展 Schema 校验 | `pytest` | Stage 2 完成后 |
| **L2 接口集成测试 (API & WS Integration)** | REST API CRUD、WebSocket 鉴权拒止、任务离线入队与上线派发、流式 Token 广播、文件上传/下载 MIME 与字节一致性 | `pytest` + `fastapi.testclient` / `httpx` | Stage 2 完成后 |
| **L3 端到端联调测试 (E2E)** | 真实启动 FastAPI 服务 + `AgentClient` SDK 连接 + 发送任务 + 流式 Token 回收 + 图片 PNG 与 ZIP 文件回传并校验 SHA-256 | `pytest` + `uvicorn` + `agent_nexus_sdk` | Stage 3 完成后 |
| **L4 前端构建与类型测试 (Frontend Build)** | TypeScript 严格类型检查 (`tsc --noEmit`)、Vite 生产构建 (`vite build`)、API 类型契约核对 | `npm run build` | Stage 4 完成后 |
| **L5 干净环境打包验收 (Release Smoke)** | 解压 `agent-nexus.zip` 到独立临时目录，检查无脏文件（`node_modules`/`__pycache__`/`.db`），运行测试套通过 | Python `zipfile` + `pytest` | Stage 6 打包后 |

## 2. 核心测试用例矩阵

### 2.1 Agent Key 管理与安全鉴权 (`tests/test_keys_and_auth.py`)
- [ ] **TC-KEY-01**：创建 Key 返回一次性明文 `an_live_...`，数据库仅保存 `key_hash` 与 `key_prefix`，后续列表接口不再泄露完整明文。
- [ ] **TC-KEY-02**：使用有效 Key 连接 `/ws/agent` 成功建联，在线状态变为 `online`；断开后状态恢复 `offline`。
- [ ] **TC-KEY-03**：使用伪造 Key 或已吊销（revoked）Key 连接 `/ws/agent` 或调用 `/api/v1/agent/tasks/pull`，服务器拒绝并返回 `401` / WS 关闭码 `4001`。
- [ ] **TC-KEY-04**：吊销正在在线的 Key 时，服务器主动断开对应 Agent WebSocket 连接。
- [ ] **TC-KEY-05**：Key 轮换（Rotate）生成新明文并使旧 Key 失效。

### 2.2 文件存储与多模态附件 (`tests/test_files_storage.py`)
- [ ] **TC-FILE-01**：上传 PNG 图片，返回 `file_id`、`mime_type=image/png`、`size`、`sha256`、`is_image=true`，下载字节与原文一致。
- [ ] **TC-FILE-02**：上传 ZIP 压缩包，返回 `mime_type=application/zip`、`is_image=false`，下载后可用 `zipfile` 正常解压并校验内部文件。
- [ ] **TC-FILE-03**：超限文件（大于配置项 `max_upload_mb`）上传被拒绝并返回 `413`。
- [ ] **TC-FILE-04**：恶意路径遍历文件名（如 `../../etc/passwd`）被安全清洗，无法逃逸存储目录。

### 2.3 会话、任务调度与流式 Token 转发 (`tests/test_tasks_and_streaming.py`)
- [ ] **TC-TASK-01**：创建会话并绑定指定 `agent_key_id`，发送消息自动创建 `queued` 状态任务。
- [ ] **TC-TASK-02**：Agent 在线时，任务立即经由 WebSocket 派发给对应 Key 的 Agent，状态变为 `assigned -> running`。
- [ ] **TC-TASK-03**：Agent 通过 `task.token` 帧连续回传多个文字 Token，前端 WebSocket `/ws/client/{session_id}` 实时按序收到每个 Token。
- [ ] **TC-TASK-04**：Agent 回传包含文本 + 图片 `file_id` + ZIP `file_id` 的 `task.complete` 帧，任务状态变为 `completed`，且会话消息历史持久化保存完整文本与附件列表。
- [ ] **TC-TASK-05**：Agent 离线时提交任务，任务保持 `queued`；待 Agent 上线后自动拉取/接收并完成处理。
- [ ] **TC-TASK-06**：通过 HTTP Pull 接口 (`GET /api/v1/agent/tasks/pull`) 拉取任务并通过 HTTP 提交结果，流程与 WebSocket 模式等价。
- [ ] **TC-TASK-07**：取消运行中的任务 (`POST /api/v1/tasks/{id}/cancel`)，状态变为 `cancelled` 并向 Agent 下发 `task.cancel` 帧。

### 2.4 系统配置与扩展架构 (`tests/test_extensions.py`)
- [ ] **TC-CFG-01**：读取和更新全局系统配置（超时时间、最大上传体积、默认 Key 等），重启后 SQLite 持久化生效。
- [ ] **TC-EXT-01**：注册 `mcp`、`sandbox`、`compute` 三类扩展配置，支持启停、更新与健康探测 (`/api/v1/extensions/{id}/test`)。
- [ ] **TC-EXT-02**：发送任务时携带 `extensions` 上下文参数（如启用指定 MCP 工具集或沙盒档位），Agent 端完整收到该扩展上下文。

### 2.5 SDK 端到端测试 (`tests/test_e2e_agent_sdk.py`)
- [ ] **TC-E2E-01**：使用 `AgentClient` 连接真实运行的中心服务器，处理包含文本流、动态生成 PNG 图片和动态生成 ZIP 压缩包的复合任务，端到端校验前端收到的文本与下载的二进制文件哈希完全一致。

## 3. 阶段验收门禁 (Quality Gates)
1. 所有 `pytest` 用例 100% 通过（0 Failed, 0 Error）。
2. 前端 `npm run build` 0 TypeScript 错误、0 打包警告阻断。
3. LaTeX 设计汇报 PDF 编译 0 报错、0 `??` 未解析引用，视觉检查排版清晰无溢出。
4. 最终 `agent-nexus.zip` 解压后目录结构与 `README.md` 描述完全一致，具备直接推送 GitHub 的条件。

### 2.6 Local Bridge 双模本地桥接端到端测试 (`tests/test_local_bridge.py`)
- [x] **TC-BRIDGE-01**：启动真实中心服务器与 `LocalBridgeDaemon`，用户带附件发任务，校验输入附件自动下载至本地 `inbox/<task_id>/`、本地 `wait` 阻塞唤醒、流式 `token` 转发及 `reply` 回传 PNG + ZIP 文件且 SHA-256 一致。
- [x] **TC-BRIDGE-02**：以真实子进程拉起 `examples/local_bridge.py stdio`，校验从 `stdout` 读取 `task.assign` JSON 行并向 `stdin` 写入 `token` 与带 PNG 附件的 `reply` 后服务端完整落库。
