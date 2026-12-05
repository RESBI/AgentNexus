import json
import uuid

from fastapi import APIRouter, Depends, HTTPException

from ..db import utc_now_iso
from ..dependencies import AppContainer, get_container
from ..models import AgentKeyCreate, AgentKeyCreatedResponse, AgentKeyResponse, model_to_dict
from ..security import generate_agent_key

router = APIRouter(prefix="/api/v1/keys", tags=["Agent Keys"])


def _row_to_key(row: dict, container: AppContainer) -> AgentKeyResponse:
    key_id = row["id"]
    return AgentKeyResponse(
        id=key_id,
        name=row["name"],
        description=row["description"],
        key_prefix=row["key_prefix"],
        status=row["status"],
        online=container.tasks.is_key_online(key_id),
        allowed_extensions=json.loads(row["allowed_extensions_json"] or "[]"),
        capabilities=container.tasks.get_agent_capabilities(key_id),
        metadata=json.loads(row["metadata_json"] or "{}"),
        created_at=row["created_at"],
        last_seen_at=row["last_seen_at"],
    )


@router.get("", response_model=list[AgentKeyResponse])
def list_keys(container: AppContainer = Depends(get_container)):
    rows = container.db.fetchall("SELECT * FROM agent_keys ORDER BY created_at DESC")
    return [_row_to_key(r, container) for r in rows]


@router.post("", response_model=AgentKeyCreatedResponse, status_code=201)
def create_key(body: AgentKeyCreate, container: AppContainer = Depends(get_container)):
    key_id = f"key_{uuid.uuid4().hex[:12]}"
    plaintext, prefix, key_hash = generate_agent_key()
    now = utc_now_iso()
    container.db.execute(
        """
        INSERT INTO agent_keys(
            id, name, description, key_prefix, key_hash, status,
            allowed_extensions_json, capabilities_json, metadata_json, created_at
        ) VALUES (?, ?, ?, ?, ?, 'active', ?, '{}', ?, ?)
        """,
        (
            key_id,
            body.name,
            body.description,
            prefix,
            key_hash,
            json.dumps(body.allowed_extensions),
            json.dumps(body.metadata),
            now,
        ),
    )
    row = container.db.fetchone("SELECT * FROM agent_keys WHERE id = ?", (key_id,))
    assert row is not None
    base = _row_to_key(row, container)
    return AgentKeyCreatedResponse(**model_to_dict(base), plaintext_key=plaintext)


@router.post("/{key_id}/rotate", response_model=AgentKeyCreatedResponse)
async def rotate_key(key_id: str, container: AppContainer = Depends(get_container)):
    row = container.db.fetchone("SELECT * FROM agent_keys WHERE id = ?", (key_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Agent key not found")
    plaintext, prefix, key_hash = generate_agent_key()
    await container.tasks.disconnect_key(key_id, reason="Key rotated")
    container.db.execute(
        "UPDATE agent_keys SET key_prefix = ?, key_hash = ?, status = 'active' WHERE id = ?",
        (prefix, key_hash, key_id),
    )
    updated = container.db.fetchone("SELECT * FROM agent_keys WHERE id = ?", (key_id,))
    assert updated is not None
    base = _row_to_key(updated, container)
    return AgentKeyCreatedResponse(**model_to_dict(base), plaintext_key=plaintext)


@router.post("/{key_id}/revoke", response_model=AgentKeyResponse)
async def revoke_key(key_id: str, container: AppContainer = Depends(get_container)):
    row = container.db.fetchone("SELECT * FROM agent_keys WHERE id = ?", (key_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Agent key not found")
    container.db.execute("UPDATE agent_keys SET status = 'revoked' WHERE id = ?", (key_id,))
    await container.tasks.disconnect_key(key_id, reason="Key revoked")
    updated = container.db.fetchone("SELECT * FROM agent_keys WHERE id = ?", (key_id,))
    assert updated is not None
    return _row_to_key(updated, container)


@router.delete("/{key_id}", status_code=204)
async def delete_key(key_id: str, container: AppContainer = Depends(get_container)):
    row = container.db.fetchone("SELECT * FROM agent_keys WHERE id = ?", (key_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Agent key not found")
    await container.tasks.disconnect_key(key_id, reason="Key deleted")
    container.db.execute("DELETE FROM agent_keys WHERE id = ?", (key_id,))
    return None
