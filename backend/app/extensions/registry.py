import json
from typing import Any

from ..db import Database, utc_now_iso
from .adapters import ComputeExtensionProvider, MCPExtensionProvider, SandboxExtensionProvider
from .base import ExtensionProvider, HealthCheckResult


class ExtensionRegistry:
    """Central registry for managing MCP, Sandbox, and Compute extension providers."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._providers: dict[str, ExtensionProvider] = {}
        self.register(MCPExtensionProvider())
        self.register(SandboxExtensionProvider())
        self.register(ComputeExtensionProvider())

    def register(self, provider: ExtensionProvider) -> None:
        self._providers[provider.kind] = provider

    def get_provider(self, kind: str) -> ExtensionProvider:
        if kind not in self._providers:
            raise ValueError(f"Unknown extension kind: {kind}")
        return self._providers[kind]

    def validate(self, kind: str, endpoint: str, config: dict[str, Any]) -> dict[str, Any]:
        return self.get_provider(kind).validate_config(endpoint, config)

    async def probe(self, ext_id: str) -> dict[str, Any]:
        row = self.db.fetchone("SELECT * FROM extensions WHERE id = ?", (ext_id,))
        if not row:
            raise KeyError(f"Extension not found: {ext_id}")
        config = json.loads(row["config_json"] or "{}")
        provider = self.get_provider(row["kind"])
        res: HealthCheckResult = await provider.health_check(row["endpoint"], config)
        now = utc_now_iso()
        self.db.execute(
            "UPDATE extensions SET health_status = ?, last_checked_at = ?, updated_at = ? WHERE id = ?",
            (res.status, now, now, ext_id),
        )
        return {
            "id": ext_id,
            "status": res.status,
            "detail": res.detail,
            "metadata": res.metadata,
            "checked_at": now,
        }

    def resolve_task_extensions(
        self,
        requested: dict[str, Any],
        allowed_kinds: list[str],
    ) -> dict[str, Any]:
        """Resolve enabled extension records requested for a task into structured context."""
        resolved: dict[str, list[dict[str, Any]]] = {"mcp": [], "sandbox": [], "compute": []}
        ext_ids: list[str] = []

        for key in ("mcp_ids", "sandbox_ids", "compute_ids", "extension_ids"):
            val = requested.get(key)
            if isinstance(val, list):
                ext_ids.extend(str(x) for x in val)
        for key in ("sandbox_id", "compute_id", "mcp_id"):
            val = requested.get(key)
            if val:
                ext_ids.append(str(val))

        if ext_ids:
            placeholders = ",".join("?" for _ in ext_ids)
            rows = self.db.fetchall(
                f"SELECT * FROM extensions WHERE id IN ({placeholders}) AND enabled = 1",
                tuple(ext_ids),
            )
        else:
            # If user didn't pick specific IDs, attach all enabled extensions permitted for this key
            rows = self.db.fetchall("SELECT * FROM extensions WHERE enabled = 1")

        for row in rows:
            kind = row["kind"]
            if kind not in allowed_kinds:
                continue
            record = {
                "id": row["id"],
                "name": row["name"],
                "kind": kind,
                "endpoint": row["endpoint"],
                "config": json.loads(row["config_json"] or "{}"),
            }
            provider = self.get_provider(kind)
            resolved[kind].append(provider.build_task_context(record))

        # Preserve any custom passthrough hints
        passthrough = {k: v for k, v in requested.items() if k not in (
            "mcp_ids", "sandbox_ids", "compute_ids", "extension_ids", "sandbox_id", "compute_id", "mcp_id"
        )}
        if passthrough:
            resolved["custom"] = passthrough  # type: ignore[assignment]
        return resolved
