import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from fastapi import WebSocket

from .db import Database, utc_now_iso
from .extensions import ExtensionRegistry
from .models import FileMeta, MessageResponse, TaskResponse, model_to_dict
from .storage import FileStorage


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class AgentConnection:
    key_id: str
    websocket: WebSocket
    agent_info: dict[str, Any] = field(default_factory=dict)
    capabilities: dict[str, Any] = field(default_factory=dict)
    connected_at: str = field(default_factory=utc_now_iso)
    last_heartbeat_at: str = field(default_factory=utc_now_iso)


class TaskManager:
    """Coordinates Agent WS connections, Frontend WS subscribers, and task lifecycle."""

    def __init__(self, db: Database, storage: FileStorage, extensions: ExtensionRegistry) -> None:
        self.db = db
        self.storage = storage
        self.extensions = extensions
        self._agent_conns: dict[str, AgentConnection] = {}
        self._session_clients: dict[str, set[WebSocket]] = {}
        self._global_clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    # ---------- Agent Connection Pool ----------

    def is_key_online(self, key_id: str) -> bool:
        return key_id in self._agent_conns

    def get_agent_capabilities(self, key_id: str) -> dict[str, Any]:
        conn = self._agent_conns.get(key_id)
        if conn:
            return conn.capabilities
        row = self.db.fetchone("SELECT capabilities_json FROM agent_keys WHERE id = ?", (key_id,))
        return json.loads(row["capabilities_json"] or "{}") if row else {}

    async def register_agent(
        self,
        key_id: str,
        websocket: WebSocket,
        agent_info: Optional[dict[str, Any]] = None,
        capabilities: Optional[dict[str, Any]] = None,
    ) -> AgentConnection:
        now = utc_now_iso()
        conn = AgentConnection(
            key_id=key_id,
            websocket=websocket,
            agent_info=agent_info or {},
            capabilities=capabilities or {},
            connected_at=now,
            last_heartbeat_at=now,
        )
        async with self._lock:
            old = self._agent_conns.get(key_id)
            self._agent_conns[key_id] = conn
        if old is not None and old.websocket is not websocket:
            try:
                await old.websocket.close(code=4002, reason="Replaced by newer agent connection")
            except Exception:
                pass

        self.db.execute(
            "UPDATE agent_keys SET last_seen_at = ?, capabilities_json = ? WHERE id = ?",
            (now, json.dumps(conn.capabilities), key_id),
        )
        await self._broadcast_presence(key_id, online=True, capabilities=conn.capabilities)
        await self.dispatch_queued_tasks_for_key(key_id)
        return conn

    async def unregister_agent(self, key_id: str, websocket: Optional[WebSocket] = None) -> None:
        removed = False
        async with self._lock:
            current = self._agent_conns.get(key_id)
            if current is not None and (websocket is None or current.websocket is websocket):
                self._agent_conns.pop(key_id, None)
                removed = True

        if removed:
            # Re-queue any tasks that were only 'assigned' (not yet completed/running) so they are not lost
            self.db.execute(
                "UPDATE tasks SET status = 'queued' WHERE agent_key_id = ? AND status = 'assigned'",
                (key_id,),
            )
            await self._broadcast_presence(key_id, online=False, capabilities={})

    async def disconnect_key(self, key_id: str, reason: str = "Key revoked") -> None:
        async with self._lock:
            conn = self._agent_conns.pop(key_id, None)
        if conn is not None:
            try:
                await conn.websocket.close(code=4001, reason=reason)
            except Exception:
                pass
            await self._broadcast_presence(key_id, online=False, capabilities={})

    async def record_heartbeat(self, key_id: str, capabilities: Optional[dict[str, Any]] = None) -> None:
        now = utc_now_iso()
        conn = self._agent_conns.get(key_id)
        if conn:
            conn.last_heartbeat_at = now
            if capabilities is not None:
                conn.capabilities = capabilities
        if capabilities is not None:
            self.db.execute(
                "UPDATE agent_keys SET last_seen_at = ?, capabilities_json = ? WHERE id = ?",
                (now, json.dumps(capabilities), key_id),
            )
        else:
            self.db.execute("UPDATE agent_keys SET last_seen_at = ? WHERE id = ?", (now, key_id))

    # ---------- Frontend Client Subscriptions ----------

    async def subscribe_session(self, session_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._session_clients.setdefault(session_id, set()).add(websocket)

    async def unsubscribe_session(self, session_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            clients = self._session_clients.get(session_id)
            if clients:
                clients.discard(websocket)
                if not clients:
                    self._session_clients.pop(session_id, None)

    async def subscribe_global(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._global_clients.add(websocket)

    async def unsubscribe_global(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._global_clients.discard(websocket)

    async def _send_to_session(self, session_id: str, event_type: str, payload: dict[str, Any]) -> None:
        frame = {"type": event_type, "payload": payload, "ts": now_ms()}
        async with self._lock:
            targets = list(self._session_clients.get(session_id, set())) + list(self._global_clients)
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(frame)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._global_clients.discard(ws)
                    if session_id in self._session_clients:
                        self._session_clients[session_id].discard(ws)

    async def _broadcast_presence(self, key_id: str, online: bool, capabilities: dict[str, Any]) -> None:
        frame = {
            "type": "agent.presence",
            "payload": {"key_id": key_id, "online": online, "capabilities": capabilities},
            "ts": now_ms(),
        }
        async with self._lock:
            targets = list(self._global_clients)
            for s in self._session_clients.values():
                targets.extend(list(s))
        for ws in set(targets):
            try:
                await ws.send_json(frame)
            except Exception:
                pass

    # ---------- Task Creation & Dispatch ----------

    async def create_and_dispatch_task(
        self,
        session_id: str,
        agent_key_id: str,
        prompt: str,
        attachment_ids: list[str],
        requested_extensions: dict[str, Any],
        timeout_sec: int,
    ) -> tuple[MessageResponse, MessageResponse, TaskResponse]:
        key_row = self.db.fetchone("SELECT * FROM agent_keys WHERE id = ?", (agent_key_id,))
        if not key_row or key_row["status"] != "active":
            raise ValueError("Target agent key not found or revoked")

        allowed_ext = json.loads(key_row["allowed_extensions_json"] or "[]")
        resolved_ext = self.extensions.resolve_task_extensions(requested_extensions, allowed_ext)

        now = utc_now_iso()
        user_msg_id = f"msg_{uuid.uuid4().hex[:16]}"
        asst_msg_id = f"msg_{uuid.uuid4().hex[:16]}"
        task_id = f"tsk_{uuid.uuid4().hex[:16]}"

        input_files = self.storage.get_many(attachment_ids)
        input_file_ids = [f.id for f in input_files]

        self.db.execute(
            """
            INSERT INTO messages(id, session_id, role, content, task_id, attachments_json, created_at)
            VALUES (?, ?, 'user', ?, ?, ?, ?)
            """,
            (user_msg_id, session_id, prompt, task_id, json.dumps(input_file_ids), now),
        )
        self.db.execute(
            """
            INSERT INTO messages(id, session_id, role, content, task_id, attachments_json, created_at)
            VALUES (?, ?, 'assistant', '', ?, '[]', ?)
            """,
            (asst_msg_id, session_id, task_id, now),
        )
        self.db.execute(
            """
            INSERT INTO tasks(
                id, session_id, agent_key_id, user_message_id, assistant_message_id,
                prompt, status, input_files_json, output_files_json, output_text,
                extensions_json, timeout_sec, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, '[]', '', ?, ?, ?)
            """,
            (
                task_id,
                session_id,
                agent_key_id,
                user_msg_id,
                asst_msg_id,
                prompt,
                json.dumps(input_file_ids),
                json.dumps(resolved_ext),
                timeout_sec,
                now,
            ),
        )
        self.db.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))

        user_msg = MessageResponse(
            id=user_msg_id,
            session_id=session_id,
            role="user",
            content=prompt,
            task_id=task_id,
            attachments=input_files,
            created_at=now,
        )
        asst_msg = MessageResponse(
            id=asst_msg_id,
            session_id=session_id,
            role="assistant",
            content="",
            task_id=task_id,
            attachments=[],
            created_at=now,
        )
        task_resp = self.get_task(task_id)
        assert task_resp is not None

        await self._send_to_session(
            session_id,
            "task.status",
            {"task_id": task_id, "message_id": asst_msg_id, "status": "queued"},
        )
        await self.dispatch_queued_tasks_for_key(agent_key_id)
        updated_task = self.get_task(task_id) or task_resp
        return user_msg, asst_msg, updated_task

    async def dispatch_queued_tasks_for_key(self, key_id: str) -> int:
        conn = self._agent_conns.get(key_id)
        if not conn:
            return 0
        rows = self.db.fetchall(
            "SELECT * FROM tasks WHERE agent_key_id = ? AND status = 'queued' ORDER BY created_at ASC",
            (key_id,),
        )
        dispatched = 0
        for row in rows:
            payload = self._build_assign_payload(row)
            try:
                await conn.websocket.send_json({"type": "task.assign", "payload": payload, "ts": now_ms()})
                self.db.execute("UPDATE tasks SET status = 'assigned' WHERE id = ?", (row["id"],))
                await self._send_to_session(
                    row["session_id"],
                    "task.status",
                    {
                        "task_id": row["id"],
                        "message_id": row["assistant_message_id"],
                        "status": "assigned",
                    },
                )
                dispatched += 1
            except Exception:
                await self.unregister_agent(key_id, conn.websocket)
                break
        return dispatched

    async def pull_next_task_http(self, key_id: str) -> Optional[dict[str, Any]]:
        """HTTP Pull fallback: claim the oldest queued task for this agent key."""
        row = self.db.fetchone(
            "SELECT * FROM tasks WHERE agent_key_id = ? AND status = 'queued' ORDER BY created_at ASC LIMIT 1",
            (key_id,),
        )
        if not row:
            return None
        now = utc_now_iso()
        self.db.execute(
            "UPDATE tasks SET status = 'assigned', started_at = COALESCE(started_at, ?) WHERE id = ?",
            (now, row["id"]),
        )
        self.db.execute("UPDATE agent_keys SET last_seen_at = ? WHERE id = ?", (now, key_id))
        await self._send_to_session(
            row["session_id"],
            "task.status",
            {
                "task_id": row["id"],
                "message_id": row["assistant_message_id"],
                "status": "assigned",
            },
        )
        return self._build_assign_payload(row)

    def _build_assign_payload(self, row: dict[str, Any]) -> dict[str, Any]:
        input_ids = json.loads(row["input_files_json"] or "[]")
        files = [model_to_dict(f) for f in self.storage.get_many(input_ids)]
        return {
            "task_id": row["id"],
            "session_id": row["session_id"],
            "prompt": row["prompt"],
            "input_attachments": files,
            "extensions": json.loads(row["extensions_json"] or "{}"),
            "timeout_sec": row["timeout_sec"],
            "created_at": row["created_at"],
        }

    # ---------- Agent Result Handling (Tokens / Status / Complete / Error) ----------

    async def handle_task_token(self, key_id: str, task_id: str, delta: str, seq: Optional[int] = None) -> None:
        row = self.db.fetchone("SELECT * FROM tasks WHERE id = ? AND agent_key_id = ?", (task_id, key_id))
        if not row or row["status"] in ("completed", "failed", "cancelled"):
            return
        now = utc_now_iso()
        new_text = (row["output_text"] or "") + delta
        self.db.execute(
            """
            UPDATE tasks
            SET status = 'running', started_at = COALESCE(started_at, ?), output_text = ?
            WHERE id = ?
            """,
            (now, new_text, task_id),
        )
        if row["assistant_message_id"]:
            self.db.execute(
                "UPDATE messages SET content = ? WHERE id = ?",
                (new_text, row["assistant_message_id"]),
            )
        await self._send_to_session(
            row["session_id"],
            "task.token",
            {
                "task_id": task_id,
                "message_id": row["assistant_message_id"],
                "delta": delta,
                "seq": seq,
            },
        )

    async def handle_task_status_update(self, key_id: str, task_id: str, status_text: str) -> None:
        row = self.db.fetchone("SELECT * FROM tasks WHERE id = ? AND agent_key_id = ?", (task_id, key_id))
        if not row or row["status"] in ("completed", "failed", "cancelled"):
            return
        now = utc_now_iso()
        self.db.execute(
            "UPDATE tasks SET status = 'running', started_at = COALESCE(started_at, ?) WHERE id = ?",
            (now, task_id),
        )
        await self._send_to_session(
            row["session_id"],
            "task.progress",
            {
                "task_id": task_id,
                "message_id": row["assistant_message_id"],
                "detail": status_text,
            },
        )

    async def handle_task_complete(
        self,
        key_id: str,
        task_id: str,
        content: Optional[str] = None,
        attachment_ids: Optional[list[str]] = None,
    ) -> Optional[TaskResponse]:
        row = self.db.fetchone("SELECT * FROM tasks WHERE id = ? AND agent_key_id = ?", (task_id, key_id))
        if not row or row["status"] == "cancelled":
            return self.get_task(task_id)

        now = utc_now_iso()
        final_text = content if (content is not None and content != "") else (row["output_text"] or "")
        files = self.storage.get_many(attachment_ids or [])
        valid_ids = [f.id for f in files]

        self.db.execute(
            """
            UPDATE tasks
            SET status = 'completed',
                started_at = COALESCE(started_at, ?),
                completed_at = ?,
                output_text = ?,
                output_files_json = ?
            WHERE id = ?
            """,
            (now, now, final_text, json.dumps(valid_ids), task_id),
        )
        if row["assistant_message_id"]:
            self.db.execute(
                "UPDATE messages SET content = ?, attachments_json = ? WHERE id = ?",
                (final_text, json.dumps(valid_ids), row["assistant_message_id"]),
            )
        self.db.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, row["session_id"]))

        await self._send_to_session(
            row["session_id"],
            "task.complete",
            {
                "task_id": task_id,
                "message_id": row["assistant_message_id"],
                "status": "completed",
                "content": final_text,
                "attachments": [model_to_dict(f) for f in files],
            },
        )
        return self.get_task(task_id)

    async def handle_task_error(self, key_id: str, task_id: str, error: str) -> Optional[TaskResponse]:
        row = self.db.fetchone("SELECT * FROM tasks WHERE id = ? AND agent_key_id = ?", (task_id, key_id))
        if not row or row["status"] == "cancelled":
            return self.get_task(task_id)

        now = utc_now_iso()
        self.db.execute(
            "UPDATE tasks SET status = 'failed', error_message = ?, completed_at = ? WHERE id = ?",
            (error, now, task_id),
        )
        if row["assistant_message_id"]:
            existing = row["output_text"] or ""
            err_content = f"{existing}\n\n[任务执行失败] {error}".strip()
            self.db.execute(
                "UPDATE messages SET content = ? WHERE id = ?",
                (err_content, row["assistant_message_id"]),
            )
        await self._send_to_session(
            row["session_id"],
            "task.error",
            {
                "task_id": task_id,
                "message_id": row["assistant_message_id"],
                "status": "failed",
                "error": error,
            },
        )
        return self.get_task(task_id)

    async def cancel_task(self, task_id: str) -> Optional[TaskResponse]:
        row = self.db.fetchone("SELECT * FROM tasks WHERE id = ?", (task_id,))
        if not row:
            return None
        if row["status"] in ("completed", "failed", "cancelled"):
            return self.get_task(task_id)

        now = utc_now_iso()
        self.db.execute(
            "UPDATE tasks SET status = 'cancelled', completed_at = ? WHERE id = ?",
            (now, task_id),
        )
        conn = self._agent_conns.get(row["agent_key_id"])
        if conn:
            try:
                await conn.websocket.send_json(
                    {"type": "task.cancel", "payload": {"task_id": task_id}, "ts": now_ms()}
                )
            except Exception:
                pass
        await self._send_to_session(
            row["session_id"],
            "task.status",
            {
                "task_id": task_id,
                "message_id": row["assistant_message_id"],
                "status": "cancelled",
            },
        )
        return self.get_task(task_id)

    # ---------- Queries ----------

    def get_task(self, task_id: str) -> Optional[TaskResponse]:
        row = self.db.fetchone("SELECT * FROM tasks WHERE id = ?", (task_id,))
        return self._row_to_task(row) if row else None

    def list_tasks(
        self,
        session_id: Optional[str] = None,
        agent_key_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[TaskResponse]:
        clauses: list[str] = []
        params: list[Any] = []
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        if agent_key_id:
            clauses.append("agent_key_id = ?")
            params.append(agent_key_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self.db.fetchall(
            f"SELECT * FROM tasks {where} ORDER BY created_at DESC LIMIT ?",
            tuple(params),
        )
        return [self._row_to_task(r) for r in rows]

    def _row_to_task(self, row: dict[str, Any]) -> TaskResponse:
        in_ids = json.loads(row["input_files_json"] or "[]")
        out_ids = json.loads(row["output_files_json"] or "[]")
        return TaskResponse(
            id=row["id"],
            session_id=row["session_id"],
            agent_key_id=row["agent_key_id"],
            user_message_id=row["user_message_id"],
            assistant_message_id=row["assistant_message_id"],
            prompt=row["prompt"],
            status=row["status"],
            input_files=self.storage.get_many(in_ids),
            output_files=self.storage.get_many(out_ids),
            output_text=row["output_text"] or "",
            extensions=json.loads(row["extensions_json"] or "{}"),
            error_message=row["error_message"],
            timeout_sec=row["timeout_sec"],
            created_at=row["created_at"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
        )
