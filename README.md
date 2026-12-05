# AgentNexus

**AgentNexus** 是一个前后端完全分离的**分布式 Agent 任务调度与多模态交互中枢**。外部 Agent 通过中心服务器签发的专属 `Agent Key` 主动建联，实时接收或拉取任务，并在处理完成后回传**流式文字（Token）**以及**图片、ZIP 压缩包等任意二进制文件**；同时内置类 Chatting 前端工作台，支持多会话管理、按 Key 精准路由、运行时配置编辑，并在核心总线上原生预留了 **MCP**、**Sandbox（沙盒）** 与 **Compute（算力计算）** 三大扩展插槽。

## 核心特性

- **双向任务调度与多模态结果回传**：支持 WebSocket 低延迟任务派发与流式 Token 实时渲染，同时提供 HTTP Pull 兜底接口；控制面与数据面分离，支持 PNG/JPEG 图片内联预览及 ZIP/PDF 等文件下载与 SHA-256 完整性校验。
- **Agent Key 鉴权与生命周期管理**：支持签发、轮换、吊销与删除 Key；生成 256-bit 熵的 `an_live_...` 密钥，数据库仅存 SHA-256 哈希；实时展示各 Key 在线状态，吊销时立即强制断开在线连接。
- **前后端分离的类 Chatting 前端**：基于 React 18 + TypeScript + Vite + Tailwind CSS，支持新建/切换/删除会话、选择调用的具体 Agent Key、上传附件、实时打字机输出、图片灯箱放大预览、系统配置编辑与扩展管理。
- **面向未来的扩展架构**：内置 `ExtensionProvider` 抽象接口与 `ExtensionRegistry`，原生支持 `mcp`、`sandbox`、`compute` 三类扩展的注册、启停、健康探测（Probe）及任务上下文自动注入。
- **零外部中间件依赖**：默认内嵌 SQLite 与本地磁盘文件存储，`git clone` 安装依赖后即可直接运行。

## 目录结构

```text
agent-nexus/
├── backend/                 # 中心服务器后端 (FastAPI + SQLite + WebSocket)
│   ├── requirements.txt
│   └── app/
│       ├── main.py          # FastAPI 入口与路由挂载
│       ├── db.py            # SQLite 7 张核心表与线程安全仓储层
│       ├── security.py      # an_live_ Key 生成与 SHA-256 常量时间校验
│       ├── storage.py       # 二进制文件存储、路径清洗与 SHA-256 校验
│       ├── task_manager.py  # 连接池、任务队列状态机、流式广播器
│       ├── extensions/      # MCP / Sandbox / Compute 扩展抽象与注册中心
│       └── routers/         # keys / sessions / tasks / files / settings / extensions / ws
├── agent_sdk/               # 独立 Python Agent SDK (WebSocket + HTTP Pull 双模)
├── examples/
│   ├── demo_agent.py        # 零外部 API Key 演示 Agent（流式文本 + PNG 图表 + ZIP 压缩包）
│   └── local_bridge.py      # 双模本地桥接客户端（Daemon+CLI 阻塞等待 / Stdio JSONL 管道）
├── frontend/                # 前后端分离前端 (React 18 + TypeScript + Vite + Tailwind)
├── tests/                   # 单元测试、接口集成测试与真实全链路 E2E 测试
└── docs/
    ├── ARCHITECTURE.md      # 系统架构详解
    ├── PROTOCOL.md          # 完整 REST / WebSocket / 文件协议规范
    ├── EXTENSIONS.md        # MCP / Sandbox / Compute 扩展开发指南
    ├── design/              # LaTeX 系统设计汇报源码与编译后 PDF
    └── notes/               # 实施落地方案与阶段性测试清单
```

## 快速开始（3 分钟跑通全链路）

### 1. 安装依赖

```bash
# 1) 安装后端与 SDK 依赖（建议 Python 3.10+）
pip install -r backend/requirements.txt
pip install -e agent_sdk

# 2) 安装前端依赖（建议 Node.js 18+）
cd frontend && npm install && cd ..
```

### 2. 启动中心服务器后端

```bash
PYTHONPATH=backend uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

后端启动后可访问交互式 OpenAPI 文档：`http://127.0.0.1:8000/docs`。

### 3. 启动前后端分离前端

新开一个终端窗口：

```bash
cd frontend && npm run dev
```

浏览器打开 `http://127.0.0.1:5173`。

### 4. 创建 Agent Key 并启动演示 Agent

1. 在前端左侧点击 **Agent Key 管理**，创建一个新 Key（例如 `Demo Worker`），复制弹窗中的明文密钥 `an_live_...`。
2. 在第三个终端启动开箱即用的演示 Agent：

```bash
python3 examples/demo_agent.py --server http://127.0.0.1:8000 --key an_live_你的密钥
```

3. 回到前端 **新建会话**，在顶部下拉框确认目标 Key 显示 **🟢 在线**，输入 `/all 生成图表和压缩包` 并发送，即可看到：
   - 实时流式打字机文字输出；
   - 自动渲染的 PNG 图表内联预览（支持点击放大与下载）；
   - 自动打包的 `task_artifacts.zip` 附件下载卡片（附带大小与 SHA-256 摘要）。


### 5. 将客户端交给本地外部 Agent（Local Bridge 本地桥接模式）

如果你想直接把客户端交给 Claude Code、Cursor、Gemini CLI 或其他本地独立 Agent 进程，让它后台监听服务器并在本地等待任务回复，支持以下两种零依赖桥接模式：

**方式 A：Daemon 守护进程 + 本地 CLI 阻塞等待**

```bash
# 1) 启动后台监听守护进程（自动下载用户上传的输入附件到 ./bridge_work/inbox/）
python3 examples/local_bridge.py daemon --server http://127.0.0.1:8000 --key an_live_你的密钥 --local-port 18765

# 2) 本地 Agent 阻塞等待下一条任务（返回 JSON 含 task_id、prompt 及本地附件路径）
python3 examples/local_bridge.py wait --local-port 18765 --timeout 60

# 3) 本地 Agent 流式推送文字 Token，并在处理完成后回传文本 + 图片/压缩包
python3 examples/local_bridge.py token <task_id> --delta "正在本地分析..."
python3 examples/local_bridge.py reply <task_id> --text "处理完成！" --file ./chart.png --file ./result.zip
```

**方式 B：Stdio JSONL 子进程管道**

```bash
python3 examples/local_bridge.py stdio --server http://127.0.0.1:8000 --key an_live_你的密钥
```
- `stdout` 逐行输出 `{"event": "task.assign", "task": {...}}`；
- `stdin` 逐行写入 `{"cmd": "token", "task_id": "...", "delta": "..."}` 或 `{"cmd": "reply", "task_id": "...", "content": "...", "files": ["./chart.png"]}`。

## 运行自动化测试

```bash
# 后端单元测试 + 集成测试 + 真实 Uvicorn + SDK 全链路 E2E 测试
python3 -m pytest -v tests/

# 前端 TypeScript 类型检查与生产构建验证
cd frontend && npm run build
```

## 详细文档

- [系统架构详解 (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md)
- [通信协议规范 (`docs/PROTOCOL.md`)](docs/PROTOCOL.md)
- [扩展开发指南 (`docs/EXTENSIONS.md`)](docs/EXTENSIONS.md)
- [系统设计汇报 PDF (`docs/design/AgentNexus_Design_Report.pdf`)](docs/design/AgentNexus_Design_Report.pdf)

## 免责声明与合规使用须知 (Disclaimer)

1. **项目定位**：AgentNexus 是一个通用的开源任务调度与交互框架，仅面向个人学习、科研实验及合法合规的分布式 Agent 工程集成。
2. **第三方服务条款合规**：本项目不内置也不绑定任何特定模型服务。使用者须自行确保所接入的 Agent、模型接口及数据源严格遵守对应服务商的服务条款（Terms of Service）与使用政策。**请勿将本项目用于绕过任何第三方消费端产品的访问限制、速率限制或安全防护，亦不得用于未经授权的转售、分发或自动化滥用**；如需长期、自动化或面向多用户接入商业模型，请使用各服务商官方授权的开发者 API 或本地自托管模型。
3. **部署安全与人工监督**：默认配置面向本地开发或受信任内网环境；如需部署至公网，请务必配置 HTTPS、访问鉴权（如 Nginx Basic Auth / OAuth / 内网穿透）及最小权限隔离。涉及财务、医疗、法律、生产环境变更等高风险操作时，必须保留人工审核环节（Human-in-the-loop）。
4. **责任限制**：本软件依据 [MIT License](LICENSE) 按“现状（AS IS）”提供，不提供任何明示或暗示的担保。因使用、修改或部署本项目（包括但不限于违反第三方条款导致的账号受限/封禁、配置不当引发的数据泄露或业务损失）所产生的一切后果，均由使用者自行承担，项目作者及贡献者不承担任何法律责任。

## License

[MIT](LICENSE)
