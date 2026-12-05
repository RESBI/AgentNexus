from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class HealthCheckResult:
    status: str  # "healthy" | "degraded" | "unreachable" | "configured"
    detail: str
    metadata: dict[str, Any] = field(default_factory=dict)


class ExtensionProvider(ABC):
    """Abstract base class for future MCP, Sandbox, and Compute extensions."""

    kind: str = ""

    @abstractmethod
    def validate_config(self, endpoint: str, config: dict[str, Any]) -> dict[str, Any]:
        """Validate and normalize extension-specific config before persistence."""

    @abstractmethod
    async def health_check(self, endpoint: str, config: dict[str, Any]) -> HealthCheckResult:
        """Probe or validate connectivity to the extension backend."""

    @abstractmethod
    def build_task_context(self, record: dict[str, Any]) -> dict[str, Any]:
        """Serialize the descriptor injected into task.assign.payload.extensions."""
