"""
Local Bridge / Sidecar Daemon & Stdio Pipe for AgentNexus
---------------------------------------------------------
Allows an external local Agent (e.g. Claude Code, Cursor, Gemini CLI, or any
custom local script/process) to run this client as a listener for the central
server, wait for incoming tasks locally, and reply with streaming tokens and
local files (images, ZIP archives, etc.).
"""

import asyncio
import json
import logging
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Optional

import httpx

from .client import AgentClient
from .context import TaskContext, TaskResult

logger = logging.getLogger("agent_nexus_sdk.bridge")


class LocalTaskSlot:
    """Holds an active TaskContext and a future awaiting the local agent's final reply."""

    def __init__(self, ctx: TaskContext, payload: dict[str, Any]) -> None:
        self.ctx = ctx
        self.payload = payload
        self.done_future: asyncio.Future[TaskResult] = asyncio.get_running_loop().create_future()


class LocalBridgeDaemon:
    """
    Connects to AgentNexus Central Server via AgentClient and exposes a local
    127.0.0.1 HTTP IPC server + local inbox directory so an external local Agent
    can block-wait for tasks and send back streaming tokens and files.
    """

    def __init__(
        self,
        server_url: str,
        api_key: str,
        local_host: str = "127.0.0.1",
        local_port: int = 18765,
        workdir: str | Path = "./bridge_work",
        name: str = "local-bridge-agent",
    ) -> None:
        self.server_url = server_url.rstrip("/")
        self.api_key = api_key
        self.local_host = local_host
        self.local_port = local_port
        self.workdir = Path(workdir).resolve()
        self.inbox_dir = self.workdir / "inbox"
        self.inbox_dir.mkdir(parents=True, exist_ok=True)

        self.agent = AgentClient(
            server_url=self.server_url,
            api_key=self.api_key,
            name=name,
            capabilities={
                "agent_type": "local-bridge-daemon",
                "supports_streaming": True,
                "supports_files": True,
                "ipc_modes": ["local_http_cli", "inbox_files"],
            },
        )
        self._pending_queue: asyncio.Queue[str] = asyncio.Queue()
        self._slots: dict[str, LocalTaskSlot] = {}
        self._ipc_server: Optional[asyncio.AbstractServer] = None
        self._bound_port: int = local_port

        self.agent.on_task(self._on_server_task)

    @property
    def bound_port(self) -> int:
        return self._bound_port

    async def _on_server_task(self, ctx: TaskContext) -> TaskResult:
        # Automatically download any user-uploaded attachments into local inbox/<task_id>/
        downloaded: list[dict[str, Any]] = []
        if ctx.input_attachments:
            att_dir = self.inbox_dir / ctx.task_id
            att_dir.mkdir(parents=True, exist_ok=True)
            for att in ctx.input_attachments:
                data = await ctx.download_attachment(att["id"])
                local_path = att_dir / att["original_name"]
                local_path.write_bytes(data)
                downloaded.append(
                    {
                        "file_id": att["id"],
                        "original_name": att["original_name"],
                        "mime_type": att["mime_type"],
                        "size_bytes": att["size_bytes"],
                        "local_path": str(local_path),
                    }
                )

        task_doc = {
            "task_id": ctx.task_id,
            "session_id": ctx.session_id,
            "prompt": ctx.prompt,
            "input_attachments": downloaded,
            "extensions": ctx.extensions,
            "timeout_sec": ctx.timeout_sec,
        }
        (self.inbox_dir / f"{ctx.task_id}.json").write_text(
            json.dumps(task_doc, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        slot = LocalTaskSlot(ctx=ctx, payload=task_doc)
        self._slots[ctx.task_id] = slot
        await self._pending_queue.put(ctx.task_id)
        await ctx.emit_status("已投递至本地 Bridge，等待本地 Agent 接管处理...")

        try:
            result = await asyncio.wait_for(slot.done_future, timeout=float(ctx.timeout_sec))
            return result
        finally:
            self._slots.pop(ctx.task_id, None)

    async def start_ipc_server(self) -> int:
        self._ipc_server = await asyncio.start_server(
            self._handle_ipc_connection,
            host=self.local_host,
            port=self.local_port,
        )
        sockets = self._ipc_server.sockets
        if sockets:
            self._bound_port = int(sockets[0].getsockname()[1])
        logger.info(
            "Local Bridge IPC listening on http://%s:%d (inbox: %s)",
            self.local_host,
            self._bound_port,
            self.inbox_dir,
        )
        return self._bound_port

    async def run_forever(self) -> None:
        await self.start_ipc_server()
        try:
            await self.agent.run_forever()
        finally:
            await self.shutdown()

    async def shutdown(self) -> None:
        self.agent.stop()
        if self._ipc_server is not None:
            self._ipc_server.close()
            await self._ipc_server.wait_closed()
            self._ipc_server = None

    # ---------- Minimal Zero-Dependency Async HTTP/1.1 Local IPC Server ----------

    async def _handle_ipc_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            req_line = await asyncio.wait_for(reader.readline(), timeout=15.0)
            if not req_line:
                return
            parts = req_line.decode("utf-8", errors="replace").strip().split(" ")
            if len(parts) < 2:
                await self._write_json(writer, 400, {"error": "Malformed HTTP request"})
                return
            method, target = parts[0].upper(), parts[1]

            headers: dict[str, str] = {}
            while True:
                line = await reader.readline()
                if not line or line in (b"\r\n", b"\n"):
                    break
                decoded = line.decode("utf-8", errors="replace").strip()
                if ":" in decoded:
                    k, v = decoded.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            content_length = int(headers.get("content-length", "0"))
            raw_body = await reader.readexactly(content_length) if content_length > 0 else b""
            body = json.loads(raw_body.decode("utf-8")) if raw_body else {}

            parsed = urllib.parse.urlsplit(target)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            status, resp_obj = await self._dispatch_local_request(method, path, qs, body)
            await self._write_json(writer, status, resp_obj)
        except Exception as exc:
            try:
                await self._write_json(writer, 500, {"error": str(exc)})
            except Exception:
                pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _write_json(self, writer: asyncio.StreamWriter, status: int, data: dict[str, Any]) -> None:
        reason = {200: "OK", 204: "No Content", 400: "Bad Request", 404: "Not Found", 500: "Internal Server Error"}.get(
            status, "OK"
        )
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        resp = (
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(payload)}\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("utf-8") + payload
        writer.write(resp)
        await writer.drain()

    async def _dispatch_local_request(
        self,
        method: str,
        path: str,
        qs: dict[str, list[str]],
        body: dict[str, Any],
    ) -> tuple[int, dict[str, Any]]:
        if method == "GET" and path == "/local/health":
            return 200, {
                "status": "ok",
                "active_tasks": list(self._slots.keys()),
                "inbox_dir": str(self.inbox_dir),
            }

        if method == "GET" and path == "/local/tasks":
            return 200, {"tasks": [s.payload for s in self._slots.values()]}

        if method == "GET" and path == "/local/tasks/next":
            timeout = float((qs.get("timeout") or ["60"])[0])
            try:
                task_id = await asyncio.wait_for(self._pending_queue.get(), timeout=timeout)
            except asyncio.TimeoutError:
                return 200, {"task": None}
            slot = self._slots.get(task_id)
            return 200, {"task": slot.payload if slot else None}

        if method == "POST" and path.startswith("/local/tasks/"):
            segs = path.strip("/").split("/")
            # /local/tasks/{task_id}/{action}
            if len(segs) != 4:
                return 404, {"error": "Unknown local endpoint"}
            task_id, action = segs[2], segs[3]
            slot = self._slots.get(task_id)
            if not slot:
                return 404, {"error": f"Active task not found: {task_id}"}

            if action == "token":
                delta = str(body.get("delta", ""))
                await slot.ctx.emit_token(delta)
                return 200, {"ok": True}

            if action == "status":
                detail = str(body.get("detail", ""))
                await slot.ctx.emit_status(detail)
                return 200, {"ok": True}

            if action == "reply":
                uploaded_ids: list[str] = []
                for fpath in body.get("files") or []:
                    meta = await slot.ctx.upload_file(fpath)
                    uploaded_ids.append(meta["id"])
                content = str(body.get("content", ""))
                if not slot.done_future.done():
                    slot.done_future.set_result(TaskResult(content=content, attachments=uploaded_ids))
                return 200, {"ok": True, "uploaded_file_ids": uploaded_ids}

            if action == "error":
                err_msg = str(body.get("error", "Local agent reported an error"))
                if not slot.done_future.done():
                    slot.done_future.set_exception(RuntimeError(err_msg))
                return 200, {"ok": True}

        return 404, {"error": f"Route not found: {method} {path}"}


# ---------- Stdio JSONL Pipe Mode ----------

async def run_stdio_bridge(server_url: str, api_key: str, workdir: str | Path = "./bridge_work") -> None:
    """
    Stdio JSONL Bridge:
    - Writes one JSON line per event to stdout:
      {"event": "bridge.ready", ...}
      {"event": "task.assign", "task": {...}}
    - Reads one JSON line per command from stdin:
      {"cmd": "token", "task_id": "...", "delta": "..."}
      {"cmd": "status", "task_id": "...", "detail": "..."}
      {"cmd": "reply", "task_id": "...", "content": "...", "files": ["/path/a.png"]}
      {"cmd": "error", "task_id": "...", "error": "..."}
    """
    inbox_dir = Path(workdir).resolve() / "inbox"
    inbox_dir.mkdir(parents=True, exist_ok=True)
    slots: dict[str, LocalTaskSlot] = {}

    def emit_stdout(obj: dict[str, Any]) -> None:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    agent = AgentClient(
        server_url=server_url,
        api_key=api_key,
        name="local-stdio-bridge",
        capabilities={
            "agent_type": "local-bridge-stdio",
            "supports_streaming": True,
            "supports_files": True,
            "ipc_modes": ["stdio_jsonl"],
        },
    )

    @agent.on_task
    async def handle_task(ctx: TaskContext) -> TaskResult:
        downloaded: list[dict[str, Any]] = []
        if ctx.input_attachments:
            att_dir = inbox_dir / ctx.task_id
            att_dir.mkdir(parents=True, exist_ok=True)
            for att in ctx.input_attachments:
                data = await ctx.download_attachment(att["id"])
                local_path = att_dir / att["original_name"]
                local_path.write_bytes(data)
                downloaded.append(
                    {
                        "file_id": att["id"],
                        "original_name": att["original_name"],
                        "mime_type": att["mime_type"],
                        "size_bytes": att["size_bytes"],
                        "local_path": str(local_path),
                    }
                )
        payload = {
            "task_id": ctx.task_id,
            "session_id": ctx.session_id,
            "prompt": ctx.prompt,
            "input_attachments": downloaded,
            "extensions": ctx.extensions,
            "timeout_sec": ctx.timeout_sec,
        }
        slot = LocalTaskSlot(ctx=ctx, payload=payload)
        slots[ctx.task_id] = slot
        emit_stdout({"event": "task.assign", "task": payload})
        try:
            return await asyncio.wait_for(slot.done_future, timeout=float(ctx.timeout_sec))
        finally:
            slots.pop(ctx.task_id, None)

    async def stdin_reader() -> None:
        loop = asyncio.get_running_loop()
        while True:
            line = await loop.run_in_executor(None, sys.stdin.readline)
            if not line:
                agent.stop()
                break
            line = line.strip()
            if not line:
                continue
            try:
                cmd_obj = json.loads(line)
                cmd = cmd_obj.get("cmd")
                tid = str(cmd_obj.get("task_id", ""))
                slot = slots.get(tid)
                if not slot:
                    emit_stdout({"event": "bridge.error", "error": f"Unknown task_id: {tid}"})
                    continue
                if cmd == "token":
                    await slot.ctx.emit_token(str(cmd_obj.get("delta", "")))
                elif cmd == "status":
                    await slot.ctx.emit_status(str(cmd_obj.get("detail", "")))
                elif cmd == "reply":
                    uploaded_ids: list[str] = []
                    for fpath in cmd_obj.get("files") or []:
                        meta = await slot.ctx.upload_file(fpath)
                        uploaded_ids.append(meta["id"])
                    if not slot.done_future.done():
                        slot.done_future.set_result(
                            TaskResult(content=str(cmd_obj.get("content", "")), attachments=uploaded_ids)
                        )
                    emit_stdout({"event": "task.replied", "task_id": tid, "uploaded_file_ids": uploaded_ids})
                elif cmd == "error":
                    if not slot.done_future.done():
                        slot.done_future.set_exception(RuntimeError(str(cmd_obj.get("error", "Error"))))
            except Exception as exc:
                emit_stdout({"event": "bridge.error", "error": str(exc)})

    emit_stdout({"event": "bridge.ready", "server": server_url})
    reader_task = asyncio.create_task(stdin_reader())
    try:
        await agent.run_forever()
    finally:
        reader_task.cancel()


# ---------- Local CLI Helper Functions (used by local Agent) ----------

def local_wait_task(local_port: int = 18765, timeout: float = 60.0) -> Optional[dict[str, Any]]:
    resp = httpx.get(
        f"http://127.0.0.1:{local_port}/local/tasks/next",
        params={"timeout": timeout},
        timeout=timeout + 10.0,
    )
    resp.raise_for_status()
    return resp.json().get("task")


def local_send_token(task_id: str, delta: str, local_port: int = 18765) -> dict[str, Any]:
    resp = httpx.post(
        f"http://127.0.0.1:{local_port}/local/tasks/{task_id}/token",
        json={"delta": delta},
        timeout=30.0,
    )
    resp.raise_for_status()
    return resp.json()


def local_send_status(task_id: str, detail: str, local_port: int = 18765) -> dict[str, Any]:
    resp = httpx.post(
        f"http://127.0.0.1:{local_port}/local/tasks/{task_id}/status",
        json={"detail": detail},
        timeout=30.0,
    )
    resp.raise_for_status()
    return resp.json()


def local_send_reply(
    task_id: str,
    content: str = "",
    files: Optional[list[str]] = None,
    local_port: int = 18765,
) -> dict[str, Any]:
    resp = httpx.post(
        f"http://127.0.0.1:{local_port}/local/tasks/{task_id}/reply",
        json={"content": content, "files": files or []},
        timeout=120.0,
    )
    resp.raise_for_status()
    return resp.json()


def local_send_error(task_id: str, error: str, local_port: int = 18765) -> dict[str, Any]:
    resp = httpx.post(
        f"http://127.0.0.1:{local_port}/local/tasks/{task_id}/error",
        json={"error": error},
        timeout=30.0,
    )
    resp.raise_for_status()
    return resp.json()
