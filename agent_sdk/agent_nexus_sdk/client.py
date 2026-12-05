import asyncio
import json
import logging
import time
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlencode

import httpx
import websockets

from .context import TaskContext, TaskResult

logger = logging.getLogger("agent_nexus_sdk")

TaskHandler = Callable[[TaskContext], Awaitable[Optional[TaskResult | str]]]


def _http_to_ws(url: str) -> str:
    url = url.rstrip("/")
    if url.startswith("https://"):
        return "wss://" + url[len("https://") :]
    if url.startswith("http://"):
        return "ws://" + url[len("http://") :]
    return url


class AgentClient:
    """Async client connecting an external Agent to AgentNexus via WebSocket or HTTP Pull."""

    def __init__(
        self,
        server_url: str,
        api_key: str,
        name: str = "python-agent",
        capabilities: Optional[dict[str, Any]] = None,
        heartbeat_sec: float = 20.0,
    ) -> None:
        self.server_url = server_url.rstrip("/")
        self.api_key = api_key
        self.name = name
        self.capabilities = capabilities or {
            "sdk": "agent-nexus-sdk/1.0",
            "supports_streaming": True,
            "supports_files": True,
            "extensions": ["mcp", "sandbox", "compute"],
        }
        self.heartbeat_sec = heartbeat_sec
        self._handler: Optional[TaskHandler] = None
        self._active_contexts: dict[str, TaskContext] = {}
        self._stop_event = asyncio.Event()

    def on_task(self, fn: TaskHandler) -> TaskHandler:
        """Decorator to register the async task handler."""
        self._handler = fn
        return fn

    def stop(self) -> None:
        self._stop_event.set()

    async def run_forever(self, reconnect_delay: float = 2.0) -> None:
        """Connect over WebSocket and handle tasks with automatic reconnection."""
        if self._handler is None:
            raise RuntimeError("No task handler registered. Use @agent.on_task")

        self._stop_event.clear()
        ws_base = _http_to_ws(self.server_url)
        query = urlencode({"api_key": self.api_key})
        ws_url = f"{ws_base}/ws/agent?{query}"

        backoff = reconnect_delay
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(ws_url, ping_interval=None) as ws:
                    backoff = reconnect_delay
                    await ws.send(
                        json.dumps(
                            {
                                "type": "agent.hello",
                                "payload": {
                                    "name": self.name,
                                    "capabilities": self.capabilities,
                                },
                                "ts": int(time.time() * 1000),
                            }
                        )
                    )
                    logger.info("Connected to AgentNexus at %s", self.server_url)
                    hb_task = asyncio.create_task(self._heartbeat_loop(ws))
                    try:
                        await self._recv_loop(ws)
                    finally:
                        hb_task.cancel()
            except websockets.InvalidStatusCode as exc:
                logger.error("Authentication/connection rejected: %s", exc)
                if getattr(exc, "status_code", None) in (401, 403):
                    break
            except Exception as exc:
                if self._stop_event.is_set():
                    break
                logger.warning("WebSocket disconnected (%s), retrying in %.1fs...", exc, backoff)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
            except asyncio.TimeoutError:
                backoff = min(backoff * 1.5, 30.0)

    async def _heartbeat_loop(self, ws: Any) -> None:
        while not self._stop_event.is_set():
            await asyncio.sleep(self.heartbeat_sec)
            try:
                await ws.send(
                    json.dumps({"type": "ping", "payload": {}, "ts": int(time.time() * 1000)})
                )
            except Exception:
                break

    async def _recv_loop(self, ws: Any) -> None:
        async for raw in ws:
            if self._stop_event.is_set():
                break
            msg = json.loads(raw)
            mtype = msg.get("type")
            payload = msg.get("payload") or {}
            if mtype == "task.assign":
                asyncio.create_task(self._execute_ws_task(ws, payload))
            elif mtype == "task.cancel":
                tid = payload.get("task_id")
                ctx = self._active_contexts.get(str(tid))
                if ctx:
                    ctx.cancelled = True

    async def _execute_ws_task(self, ws: Any, payload: dict[str, Any]) -> None:
        task_id = str(payload["task_id"])

        async def send_token(tid: str, delta: str, seq: int) -> None:
            await ws.send(
                json.dumps(
                    {
                        "type": "task.token",
                        "payload": {"task_id": tid, "delta": delta, "seq": seq},
                        "ts": int(time.time() * 1000),
                    }
                )
            )

        async def send_status(tid: str, detail: str) -> None:
            await ws.send(
                json.dumps(
                    {
                        "type": "task.status",
                        "payload": {"task_id": tid, "detail": detail},
                        "ts": int(time.time() * 1000),
                    }
                )
            )

        ctx = TaskContext(
            task_id=task_id,
            session_id=str(payload.get("session_id", "")),
            prompt=str(payload.get("prompt", "")),
            input_attachments=list(payload.get("input_attachments") or []),
            extensions=dict(payload.get("extensions") or {}),
            timeout_sec=int(payload.get("timeout_sec", 300)),
            server_http_url=self.server_url,
            api_key=self.api_key,
            send_token_cb=send_token,
            send_status_cb=send_status,
        )
        self._active_contexts[task_id] = ctx
        try:
            assert self._handler is not None
            res = await self._handler(ctx)
            if ctx.cancelled:
                return
            if isinstance(res, TaskResult):
                final_content = res.content or ctx.accumulated_text
                attachments = list(dict.fromkeys(ctx.uploaded_file_ids + res.attachments))
            elif isinstance(res, str):
                final_content = res or ctx.accumulated_text
                attachments = ctx.uploaded_file_ids
            else:
                final_content = ctx.accumulated_text
                attachments = ctx.uploaded_file_ids

            await ws.send(
                json.dumps(
                    {
                        "type": "task.complete",
                        "payload": {
                            "task_id": task_id,
                            "content": final_content,
                            "attachments": attachments,
                        },
                        "ts": int(time.time() * 1000),
                    }
                )
            )
        except Exception as exc:
            logger.exception("Task %s failed", task_id)
            try:
                await ws.send(
                    json.dumps(
                        {
                            "type": "task.error",
                            "payload": {"task_id": task_id, "error": str(exc)},
                            "ts": int(time.time() * 1000),
                        }
                    )
                )
            except Exception:
                pass
        finally:
            self._active_contexts.pop(task_id, None)

    async def pull_once_http(self) -> bool:
        """HTTP Pull fallback: pull and process at most one queued task via REST."""
        if self._handler is None:
            raise RuntimeError("No task handler registered. Use @agent.on_task")

        headers = {"X-Agent-Key": self.api_key}
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.get(f"{self.server_url}/api/v1/agent/tasks/pull", headers=headers)
            resp.raise_for_status()
            payload = resp.json().get("task")
            if not payload:
                return False

            task_id = str(payload["task_id"])

            async def send_token(tid: str, delta: str, seq: int) -> None:
                await client.post(
                    f"{self.server_url}/api/v1/agent/tasks/{tid}/token",
                    headers=headers,
                    json={"delta": delta, "seq": seq},
                )

            async def send_status(tid: str, detail: str) -> None:
                return None

            ctx = TaskContext(
                task_id=task_id,
                session_id=str(payload.get("session_id", "")),
                prompt=str(payload.get("prompt", "")),
                input_attachments=list(payload.get("input_attachments") or []),
                extensions=dict(payload.get("extensions") or {}),
                timeout_sec=int(payload.get("timeout_sec", 300)),
                server_http_url=self.server_url,
                api_key=self.api_key,
                send_token_cb=send_token,
                send_status_cb=send_status,
            )
            try:
                res = await self._handler(ctx)
                if isinstance(res, TaskResult):
                    content = res.content or ctx.accumulated_text
                    attachments = list(dict.fromkeys(ctx.uploaded_file_ids + res.attachments))
                elif isinstance(res, str):
                    content = res or ctx.accumulated_text
                    attachments = ctx.uploaded_file_ids
                else:
                    content = ctx.accumulated_text
                    attachments = ctx.uploaded_file_ids

                await client.post(
                    f"{self.server_url}/api/v1/agent/tasks/{task_id}/complete",
                    headers=headers,
                    json={"content": content, "attachments": attachments},
                )
            except Exception as exc:
                await client.post(
                    f"{self.server_url}/api/v1/agent/tasks/{task_id}/complete",
                    headers=headers,
                    json={"error": str(exc)},
                )
            return True
