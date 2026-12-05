import json
import uuid

from fastapi import APIRouter, Depends, HTTPException

from ..db import utc_now_iso
from ..dependencies import AppContainer, get_container
from ..models import (
    MessageResponse,
    SendMessageRequest,
    SendMessageResponse,
    SessionCreate,
    SessionResponse,
    SessionUpdate,
)

router = APIRouter(prefix="/api/v1/sessions", tags=["Sessions & Chat"])


def _row_to_session(row: dict) -> SessionResponse:
    return SessionResponse(
        id=row["id"],
        title=row["title"],
        agent_key_id=row["agent_key_id"],
        config=json.loads(row["config_json"] or "{}"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_message(row: dict, container: AppContainer) -> MessageResponse:
    att_ids = json.loads(row["attachments_json"] or "[]")
    return MessageResponse(
        id=row["id"],
        session_id=row["session_id"],
        role=row["role"],
        content=row["content"],
        task_id=row["task_id"],
        attachments=container.storage.get_many(att_ids),
        created_at=row["created_at"],
    )


@router.get("", response_model=list[SessionResponse])
def list_sessions(container: AppContainer = Depends(get_container)):
    rows = container.db.fetchall("SELECT * FROM sessions ORDER BY updated_at DESC")
    return [_row_to_session(r) for r in rows]


@router.post("", response_model=SessionResponse, status_code=201)
def create_session(body: SessionCreate, container: AppContainer = Depends(get_container)):
    session_id = f"ses_{uuid.uuid4().hex[:14]}"
    now = utc_now_iso()
    cfg = container.db.get_config()
    key_id = body.agent_key_id or cfg.get("default_agent_key_id")
    container.db.execute(
        """
        INSERT INTO sessions(id, title, agent_key_id, config_json, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (session_id, body.title, key_id, json.dumps(body.config), now, now),
    )
    row = container.db.fetchone("SELECT * FROM sessions WHERE id = ?", (session_id,))
    assert row is not None
    return _row_to_session(row)


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(session_id: str, container: AppContainer = Depends(get_container)):
    row = container.db.fetchone("SELECT * FROM sessions WHERE id = ?", (session_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")
    return _row_to_session(row)


@router.patch("/{session_id}", response_model=SessionResponse)
def update_session(session_id: str, body: SessionUpdate, container: AppContainer = Depends(get_container)):
    row = container.db.fetchone("SELECT * FROM sessions WHERE id = ?", (session_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")
    title = body.title if body.title is not None else row["title"]
    agent_key_id = body.agent_key_id if body.agent_key_id is not None else row["agent_key_id"]
    config_json = json.dumps(body.config) if body.config is not None else row["config_json"]
    now = utc_now_iso()
    container.db.execute(
        "UPDATE sessions SET title = ?, agent_key_id = ?, config_json = ?, updated_at = ? WHERE id = ?",
        (title, agent_key_id, config_json, now, session_id),
    )
    updated = container.db.fetchone("SELECT * FROM sessions WHERE id = ?", (session_id,))
    assert updated is not None
    return _row_to_session(updated)


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: str, container: AppContainer = Depends(get_container)):
    row = container.db.fetchone("SELECT * FROM sessions WHERE id = ?", (session_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")
    container.db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    return None


@router.get("/{session_id}/messages", response_model=list[MessageResponse])
def list_messages(session_id: str, container: AppContainer = Depends(get_container)):
    row = container.db.fetchone("SELECT id FROM sessions WHERE id = ?", (session_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")
    rows = container.db.fetchall(
        "SELECT * FROM messages WHERE session_id = ? ORDER BY created_at ASC",
        (session_id,),
    )
    return [_row_to_message(r, container) for r in rows]


@router.post("/{session_id}/messages", response_model=SendMessageResponse, status_code=201)
async def send_message(
    session_id: str,
    body: SendMessageRequest,
    container: AppContainer = Depends(get_container),
):
    sess = container.db.fetchone("SELECT * FROM sessions WHERE id = ?", (session_id,))
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")

    cfg = container.db.get_config()
    target_key_id = body.agent_key_id or sess["agent_key_id"] or cfg.get("default_agent_key_id")
    if not target_key_id:
        raise HTTPException(status_code=400, detail="No agent_key_id selected for this session or message")

    sess_cfg = json.loads(sess["config_json"] or "{}")
    merged_ext = dict(sess_cfg.get("extensions", {}))
    merged_ext.update(body.extensions)
    timeout_sec = body.timeout_sec or int(cfg.get("default_timeout_sec", 300))

    try:
        user_msg, asst_msg, task = await container.tasks.create_and_dispatch_task(
            session_id=session_id,
            agent_key_id=target_key_id,
            prompt=body.content,
            attachment_ids=body.attachment_ids,
            requested_extensions=merged_ext,
            timeout_sec=timeout_sec,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return SendMessageResponse(user_message=user_msg, assistant_message=asst_msg, task=task)
