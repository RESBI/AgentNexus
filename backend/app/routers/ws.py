from typing import Optional

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from ..dependencies import AppContainer, authenticate_agent_key_value
from ..task_manager import now_ms

router = APIRouter(tags=["WebSockets"])


@router.websocket("/ws/agent")
async def ws_agent(
    websocket: WebSocket,
    api_key: Optional[str] = Query(default=None),
):
    container: AppContainer = websocket.app.state.container
    raw_key = api_key or websocket.headers.get("x-agent-key")
    key_row = authenticate_agent_key_value(container.db, raw_key)
    if not key_row:
        await websocket.close(code=4001, reason="Invalid or revoked agent key")
        return

    key_id = key_row["id"]
    await websocket.accept()
    await container.tasks.register_agent(key_id, websocket)
    await websocket.send_json(
        {
            "type": "server.welcome",
            "payload": {
                "key_id": key_id,
                "key_name": key_row["name"],
                "protocol_version": "1.0",
            },
            "ts": now_ms(),
        }
    )

    try:
        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type", "")
            payload = msg.get("payload") or {}

            if msg_type == "agent.hello":
                await container.tasks.record_heartbeat(
                    key_id,
                    capabilities=payload.get("capabilities") or {},
                )
            elif msg_type == "ping":
                await container.tasks.record_heartbeat(key_id)
                await websocket.send_json({"type": "pong", "payload": {}, "ts": now_ms()})
            elif msg_type == "task.token":
                await container.tasks.handle_task_token(
                    key_id=key_id,
                    task_id=str(payload.get("task_id", "")),
                    delta=str(payload.get("delta", "")),
                    seq=payload.get("seq"),
                )
            elif msg_type == "task.status":
                await container.tasks.handle_task_status_update(
                    key_id=key_id,
                    task_id=str(payload.get("task_id", "")),
                    status_text=str(payload.get("detail", "")),
                )
            elif msg_type == "task.complete":
                await container.tasks.handle_task_complete(
                    key_id=key_id,
                    task_id=str(payload.get("task_id", "")),
                    content=payload.get("content"),
                    attachment_ids=payload.get("attachments") or [],
                )
            elif msg_type == "task.error":
                await container.tasks.handle_task_error(
                    key_id=key_id,
                    task_id=str(payload.get("task_id", "")),
                    error=str(payload.get("error", "Unknown agent error")),
                )
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await container.tasks.unregister_agent(key_id, websocket)


@router.websocket("/ws/client/{session_id}")
async def ws_client_session(websocket: WebSocket, session_id: str):
    container: AppContainer = websocket.app.state.container
    await websocket.accept()
    await container.tasks.subscribe_session(session_id, websocket)
    try:
        while True:
            msg = await websocket.receive_json()
            if msg.get("type") == "ping":
                await websocket.send_json({"type": "pong", "payload": {}, "ts": now_ms()})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await container.tasks.unsubscribe_session(session_id, websocket)


@router.websocket("/ws/client")
async def ws_client_global(websocket: WebSocket):
    container: AppContainer = websocket.app.state.container
    await websocket.accept()
    await container.tasks.subscribe_global(websocket)
    try:
        while True:
            msg = await websocket.receive_json()
            if msg.get("type") == "ping":
                await websocket.send_json({"type": "pong", "payload": {}, "ts": now_ms()})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await container.tasks.unsubscribe_global(websocket)
