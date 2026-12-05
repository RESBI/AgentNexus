# AgentNexus 扩展架构开发指南 (EXTENSIONS)

AgentNexus 在核心任务总线上原生预留了 **MCP（Model Context Protocol）**、**Sandbox（沙盒隔离）** 与 **Compute（异构算力）** 三大扩展域，使系统在未来接入外部工具生态、安全代码执行和 GPU/分布式计算集群时，无需修改核心任务调度与通信协议。

## 1. 扩展抽象接口 (`backend/app/extensions/base.py`)

所有扩展适配器均继承自 `ExtensionProvider`：

```python
class ExtensionProvider(ABC):
    kind: str = ""

    @abstractmethod
    def validate_config(self, endpoint: str, config: dict[str, Any]) -> dict[str, Any]:
        """校验并标准化配置字段，在写入 SQLite 前调用。"""

    @abstractmethod
    async def health_check(self, endpoint: str, config: dict[str, Any]) -> HealthCheckResult:
        """响应前端或 API 的 /api/v1/extensions/{id}/test 探测请求。"""

    @abstractmethod
    def build_task_context(self, record: dict[str, Any]) -> dict[str, Any]:
        """构造随 task.assign.payload.extensions 下发给 Agent 的标准描述符。"""
```

## 2. 内置三域配置 Schema (`backend/app/extensions/adapters.py`)

### 2.1 MCP 扩展 (`kind = "mcp"`)
- `transport`：`stdio` | `sse` | `streamable_http`
- `command` / `args`：`stdio` 模式下的启动命令与参数
- `allowed_tools`：允许暴露给 Agent 的工具名白名单
- `headers`：`sse` / `streamable_http` 透传鉴权头

### 2.2 Sandbox 沙盒扩展 (`kind = "sandbox"`)
- `runtime`：`docker` | `gvisor` | `microvm` | `wasm` | `local_restricted`
- `image`：容器镜像名称（默认 `python:3.11-slim`）
- `cpu_limit` / `memory_mb` / `timeout_sec`：资源配额
- `network_enabled`：是否允许沙盒出网（默认 `false`）

### 2.3 Compute 算力扩展 (`kind = "compute"`)
- `backend`：`local_pool` | `ray` | `kubernetes` | `slurm` | `custom_http`
- `accelerator`：加速器类型（如 `cpu`, `nvidia-a100`, `nvidia-h100`）
- `gpu_count` / `queue_name` / `priority`：算力队列路由参数

## 3. 任务下发时的自动注入流程

1. 每个 `AgentKey` 拥有 `allowed_extensions` 权限列表（如 `["mcp", "sandbox"]`）。
2. 前端在会话中发送任务时，可通过 `extensions` 字段显式指定 `mcp_ids`、`sandbox_id`、`compute_id`；若未显式指定，`ExtensionRegistry.resolve_task_extensions()` 会自动注入该 Key 权限范围内所有处于 `enabled = 1` 状态的扩展。
3. 外部 Agent 在 `TaskContext.extensions` 中直接读取结构化上下文：

```python
@agent.on_task
async def handle(ctx: TaskContext):
    mcp_servers = ctx.extensions.get("mcp", [])
    sandbox_profiles = ctx.extensions.get("sandbox", [])
    compute_targets = ctx.extensions.get("compute", [])
    # 按需初始化 MCP Client、拉起沙盒或提交远程计算作业
```

## 4. 如何接入新的真实后端或第四类扩展域

1. 在 `backend/app/extensions/adapters.py` 中强化对应 `health_check()`（例如实际发起 SSE 握手、Docker Daemon ping 或 Ray Cluster 状态检查），或新增子类实现自定义 `kind`。
2. 在 `ExtensionRegistry.__init__()` 中调用 `self.register(YourProvider())`。
3. 同步在 `backend/app/models.py` 的 `ExtensionKind` 与 `frontend/src/components/ExtensionsPanel.tsx` 中添加标签页即可完成全栈接入。
