# AgentNexus 实施落地方案 (Implementation Plan)

> 本文档为 AgentNexus 项目的本地工程落地规划与阶段性检查清单（Checklist），指导从架构设计到代码实现、测试验证及 GitHub 发布的全过程。

## 1. 项目总览与技术选型

| 层级 | 技术栈 | 核心职责 |
| :--- | :--- | :--- |
| **中心服务器后端 (`backend/`)** | Python 3.10+, FastAPI, Uvicorn, Pydantic v2, SQLite (内置 `sqlite3`), WebSockets | Agent Key 鉴权与生命周期管理、任务队列与调度引擎、流式 Token 转发、二进制文件存储与校验、会话/配置持久化、扩展注册中心 |
| **Agent SDK 与示例 (`agent_sdk/`, `examples/`)** | Python 3.10+, `websockets`, `httpx` | 封装 Agent 建联、心跳保活、断线重连、任务拉取/接收、流式 Token 上报、图片/压缩包等多模态文件回传 |
| **前后端分离前端 (`frontend/`)** | React 18, TypeScript, Vite, Tailwind CSS, Lucide Icons | 类 ChatGPT 会话交互界面、流式打字机渲染、图片预览与文件下载卡片、Agent Key 创建与在线状态监控、系统配置编辑、MCP/沙盒/计算扩展管理 |
| **文档与设计汇报 (`docs/`)** | LaTeX (`lualatex` + TikZ) -> PDF, Markdown | 系统设计汇报 PDF、`ARCHITECTURE.md`、`PROTOCOL.md`、`EXTENSIONS.md`、`README.md` |

## 2. 目标仓库目录结构

```text
agent-nexus/
├── README.md                        # 项目总览、快速开始、截图/架构说明
├── LICENSE                          # MIT License
├── .gitignore                       # Git 忽略规则
├── Makefile                         # 常用开发/测试/构建快捷命令
├── docker-compose.yml               # 可选一键容器编排
├── backend/                         # 中心服务器后端 (FastAPI)
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                  # FastAPI 入口、CORS、生命周期
│   │   ├── config.py                # 环境变量与默认路径配置
│   │   ├── db.py                    # SQLite 初始化、表结构与连接管理
│   │   ├── models.py                # Pydantic v2 请求/响应/协议模型
│   │   ├── security.py              # API Key 生成 (an_live_...)、SHA-256 哈希校验
│   │   ├── storage.py               # 本地磁盘文件存储、SHA-256、MIME 识别
│   │   ├── task_manager.py          # 内存+DB 协同任务调度、Agent 连接池、Client 广播器
│   │   ├── extensions/              # 扩展架构预留 (MCP / Sandbox / Compute)
│   │   │   ├── base.py              # ExtensionProvider 抽象基类与生命周期钩子
│   │   │   ├── registry.py          # 扩展注册中心与路由分发
│   │   │   ├── mcp_adapter.py       # MCP 协议扩展接口与桩实现
│   │   │   ├── sandbox_adapter.py   # 沙盒执行扩展接口与桩实现
│   │   │   └── compute_adapter.py   # 计算节点扩展接口与桩实现
│   │   └── routers/
│   │       ├── keys.py              # /api/v1/keys CRUD、吊销、在线状态
│   │       ├── sessions.py          # /api/v1/sessions 与消息/任务提交
│   │       ├── tasks.py             # /api/v1/tasks 查询、取消、HTTP Pull 兜底
│   │       ├── files.py             # /api/v1/files 上传、下载、元数据
│   │       ├── settings.py          # /api/v1/config 运行时配置读写
│   │       ├── extensions.py        # /api/v1/extensions 扩展管理与健康探测
│   │       └── ws.py                # /ws/agent 与 /ws/client/{session_id}
├── agent_sdk/                       # 独立 Python Agent SDK
│   ├── pyproject.toml
│   └── agent_nexus_sdk/
│       ├── __init__.py
│       ├── client.py                # WebSocket + HTTP Pull 双模 Agent 客户端
│       ├── context.py               # TaskContext (emit_token, upload_file, emit_status)
│       └── protocol.py              # 帧格式定义
├── examples/
│   └── demo_agent.py                # 零外部依赖演示 Agent（支持流式文本、生成 PNG 图表、打包 ZIP）
├── frontend/                        # 前后端分离前端 (React + Vite + TS + Tailwind)
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── api/client.ts            # REST API + WebSocket 封装
│       ├── types/index.ts           # 前后端对齐的 TypeScript 类型
│       └── components/
│           ├── Sidebar.tsx          # 会话列表与导航
│           ├── ChatView.tsx         # 聊天主区、Key 选择器、流式渲染、文件预览/下载
│           ├── KeyManager.tsx       # Agent Key 创建、复制、在线状态、吊销
│           ├── SettingsPanel.tsx    # 中心服务器运行时配置编辑器
│           └── ExtensionsPanel.tsx  # MCP / 沙盒 / 计算扩展配置中心
├── tests/                           # 自动化测试套件
│   ├── test_keys_and_auth.py
│   ├── test_files_storage.py
│   ├── test_tasks_and_streaming.py
│   ├── test_extensions.py
│   └── test_e2e_agent_sdk.py
└── docs/
    ├── ARCHITECTURE.md
    ├── PROTOCOL.md
    ├── EXTENSIONS.md
    └── notes/
        ├── IMPLEMENTATION_PLAN.md
        └── TESTING_PLAN.md
```

## 3. 分阶段实施路线与里程碑

### Stage 1：架构设计与 LaTeX 报告输出
- [x] 完成需求拆解与系统边界定义
- [ ] 输出完整从粗到细的 LaTeX 设计汇报报告并编译为 PDF（含系统分层架构图、任务流转时序图、任务状态机图、数据库 ER 关系表、扩展架构图）
- [ ] 沉淀本地实施计划与测试计划 Markdown 笔记

### Stage 2：核心后端与数据层 (`backend/`)
- [ ] 初始化 SQLite Schema：`agent_keys`, `sessions`, `messages`, `tasks`, `files`, `system_config`, `extensions`
- [ ] 实现 Key 生成（前缀 `an_live_` + 32 字节随机熵，数据库仅存 SHA-256 哈希与前缀）与鉴权依赖
- [ ] 实现文件存储服务（安全文件名清洗、SHA-256 校验、大小限制、支持图片内联预览与任意二进制附件下载）
- [ ] 实现 `TaskManager`：维护 `key_id -> AgentConnection` 映射、`session_id -> Set[ClientWS]` 映射、任务状态机（`queued -> assigned -> running -> completed/failed/cancelled`）、离线排队与上线自动派发
- [ ] 实现双模 Agent 通信：WebSocket 主通道（低延迟推拉+流式 Token）与 HTTP Pull 兜底接口
- [ ] 实现扩展注册中心与 MCP / Sandbox / Compute 三个抽象扩展域

### Stage 3：Agent SDK 与可运行示例 (`agent_sdk/`, `examples/`)
- [ ] 编写异步 `AgentClient`，支持 `@agent.on_task` 装饰器注册处理函数
- [ ] 实现 `TaskContext`：`emit_token()`、`emit_status()`、`upload_file()`、`download_attachment()`
- [ ] 实现 `demo_agent.py`，开箱即用演示流式文本、动态 PNG 图像生成与 ZIP 归档回传

### Stage 4：前后端分离 Chatting 前端 (`frontend/`)
- [ ] 搭建 Vite + React + TypeScript + Tailwind 工程，配置 `/api` 与 `/ws` 开发代理
- [ ] 实现多会话聊天界面：支持选择目标 Agent Key（显示实时在线状态）、发送文字与附件、实时渲染流式 Token、图片灯箱预览、ZIP/通用文件卡片下载
- [ ] 实现 Key 管理、配置编辑与扩展中心页面
- [ ] 执行 TypeScript 类型检查与生产打包 (`npm run build`)

### Stage 5：分层测试与端到端验收
- [ ] 运行全部后端单元测试与集成测试 (`pytest`)
- [ ] 运行 Agent SDK ↔ 中心服务器 ↔ 模拟前端 WebSocket 的完整 E2E 测试（含文本流 + 图片 + ZIP 文件完整性 SHA-256 校验）
- [ ] 验证前后端独立启动与联调

### Stage 6：文档完善与 GitHub 仓库打包
- [ ] 基于最终代码编写 `README.md`、`docs/ARCHITECTURE.md`、`docs/PROTOCOL.md`、`docs/EXTENSIONS.md`
- [ ] 清理临时构建产物，打包为可直接解压上传 GitHub 的 `agent-nexus.zip`

### Stage 7（增补）：Local Bridge 双模本地代理桥接
- [x] 在 `agent_sdk/agent_nexus_sdk/bridge.py` 实现 `LocalBridgeDaemon`（127.0.0.1 本地 HTTP IPC + 自动下载输入附件至 `inbox/`）与 `run_stdio_bridge()`（Stdio JSONL 管道）
- [x] 提供独立命令行脚本 `examples/local_bridge.py`（`daemon` / `stdio` / `wait` / `token` / `status` / `reply` / `error`）
- [x] 增补 `tests/test_local_bridge.py` 端到端测试，更新 LaTeX 设计报告至 v1.1 并同步所有项目文档
