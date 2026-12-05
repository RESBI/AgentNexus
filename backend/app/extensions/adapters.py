from typing import Any
from .base import ExtensionProvider, HealthCheckResult


class MCPExtensionProvider(ExtensionProvider):
    """Model Context Protocol (MCP) server extension adapter."""

    kind = "mcp"

    def validate_config(self, endpoint: str, config: dict[str, Any]) -> dict[str, Any]:
        transport = config.get("transport", "sse")
        if transport not in ("stdio", "sse", "streamable_http"):
            raise ValueError(f"Unsupported MCP transport: {transport}")
        return {
            "transport": transport,
            "command": config.get("command", ""),
            "args": list(config.get("args", [])),
            "allowed_tools": list(config.get("allowed_tools", [])),
            "headers": dict(config.get("headers", {})),
        }

    async def health_check(self, endpoint: str, config: dict[str, Any]) -> HealthCheckResult:
        transport = config.get("transport", "sse")
        if transport == "stdio" and config.get("command"):
            return HealthCheckResult(
                status="configured",
                detail=f"MCP stdio command configured: {config['command']}",
                metadata={"transport": "stdio"},
            )
        if endpoint:
            return HealthCheckResult(
                status="configured",
                detail=f"MCP {transport} endpoint registered: {endpoint}",
                metadata={"transport": transport, "endpoint": endpoint},
            )
        return HealthCheckResult(
            status="degraded",
            detail="Missing endpoint or stdio command for MCP server",
        )

    def build_task_context(self, record: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": record["id"],
            "name": record["name"],
            "kind": self.kind,
            "endpoint": record["endpoint"],
            "config": record["config"],
        }


class SandboxExtensionProvider(ExtensionProvider):
    """Isolated execution sandbox extension adapter (Docker / gVisor / WASM)."""

    kind = "sandbox"

    def validate_config(self, endpoint: str, config: dict[str, Any]) -> dict[str, Any]:
        runtime = config.get("runtime", "docker")
        if runtime not in ("docker", "gvisor", "microvm", "wasm", "local_restricted"):
            raise ValueError(f"Unsupported sandbox runtime: {runtime}")
        return {
            "runtime": runtime,
            "image": config.get("image", "python:3.11-slim"),
            "cpu_limit": float(config.get("cpu_limit", 1.0)),
            "memory_mb": int(config.get("memory_mb", 512)),
            "network_enabled": bool(config.get("network_enabled", False)),
            "timeout_sec": int(config.get("timeout_sec", 60)),
        }

    async def health_check(self, endpoint: str, config: dict[str, Any]) -> HealthCheckResult:
        runtime = config.get("runtime", "docker")
        return HealthCheckResult(
            status="configured",
            detail=f"Sandbox profile ready ({runtime}, {config.get('memory_mb', 512)}MB RAM)",
            metadata={"runtime": runtime},
        )

    def build_task_context(self, record: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": record["id"],
            "name": record["name"],
            "kind": self.kind,
            "endpoint": record["endpoint"],
            "profile": record["config"],
        }


class ComputeExtensionProvider(ExtensionProvider):
    """Remote / heterogeneous compute pool extension adapter (GPU / Ray / K8s)."""

    kind = "compute"

    def validate_config(self, endpoint: str, config: dict[str, Any]) -> dict[str, Any]:
        backend = config.get("backend", "local_pool")
        if backend not in ("local_pool", "ray", "kubernetes", "slurm", "custom_http"):
            raise ValueError(f"Unsupported compute backend: {backend}")
        return {
            "backend": backend,
            "accelerator": config.get("accelerator", "cpu"),
            "gpu_count": int(config.get("gpu_count", 0)),
            "queue_name": config.get("queue_name", "default"),
            "priority": int(config.get("priority", 5)),
        }

    async def health_check(self, endpoint: str, config: dict[str, Any]) -> HealthCheckResult:
        backend = config.get("backend", "local_pool")
        return HealthCheckResult(
            status="configured",
            detail=f"Compute target registered ({backend} / {config.get('accelerator', 'cpu')})",
            metadata={"backend": backend},
        )

    def build_task_context(self, record: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": record["id"],
            "name": record["name"],
            "kind": self.kind,
            "endpoint": record["endpoint"],
            "resources": record["config"],
        }
