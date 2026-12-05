from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional
import mimetypes

import httpx


@dataclass
class TaskResult:
    """Optional return object from a task handler."""

    content: str = ""
    attachments: list[str] = field(default_factory=list)


class TaskContext:
    """Execution context passed to an Agent's task handler."""

    def __init__(
        self,
        *,
        task_id: str,
        session_id: str,
        prompt: str,
        input_attachments: list[dict[str, Any]],
        extensions: dict[str, Any],
        timeout_sec: int,
        server_http_url: str,
        api_key: str,
        send_token_cb: Callable[[str, str, int], Awaitable[None]],
        send_status_cb: Callable[[str, str], Awaitable[None]],
    ) -> None:
        self.task_id = task_id
        self.session_id = session_id
        self.prompt = prompt
        self.input_attachments = input_attachments
        self.extensions = extensions
        self.timeout_sec = timeout_sec
        self._server_http_url = server_http_url.rstrip("/")
        self._api_key = api_key
        self._send_token_cb = send_token_cb
        self._send_status_cb = send_status_cb
        self._seq = 0
        self._tokens: list[str] = []
        self._uploaded_file_ids: list[str] = []
        self.cancelled = False

    @property
    def accumulated_text(self) -> str:
        return "".join(self._tokens)

    @property
    def uploaded_file_ids(self) -> list[str]:
        return list(self._uploaded_file_ids)

    async def emit_token(self, delta: str) -> None:
        """Stream a text token/chunk back to the central server and frontend."""
        if not delta or self.cancelled:
            return
        self._seq += 1
        self._tokens.append(delta)
        await self._send_token_cb(self.task_id, delta, self._seq)

    async def emit_status(self, detail: str) -> None:
        """Emit a progress/status message (e.g. 'Generating chart...')."""
        if self.cancelled:
            return
        await self._send_status_cb(self.task_id, detail)

    async def upload_bytes(
        self,
        data: bytes,
        filename: str,
        mime_type: Optional[str] = None,
    ) -> dict[str, Any]:
        """Upload raw bytes (PNG, ZIP, PDF, etc.) to the central server and attach to this task."""
        resolved_mime = mime_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{self._server_http_url}/api/v1/files/upload",
                headers={"X-Agent-Key": self._api_key},
                files={"file": (filename, data, resolved_mime)},
            )
            resp.raise_for_status()
            meta = resp.json()
        self._uploaded_file_ids.append(meta["id"])
        return meta

    async def upload_file(self, path: str | Path, mime_type: Optional[str] = None) -> dict[str, Any]:
        """Upload a local file from disk and attach to this task."""
        p = Path(path)
        return await self.upload_bytes(p.read_bytes(), p.name, mime_type=mime_type)

    async def download_attachment(self, file_id: str) -> bytes:
        """Download a user-uploaded input attachment by file_id."""
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.get(
                f"{self._server_http_url}/api/v1/files/{file_id}/download",
                headers={"X-Agent-Key": self._api_key},
            )
            resp.raise_for_status()
            return resp.content
