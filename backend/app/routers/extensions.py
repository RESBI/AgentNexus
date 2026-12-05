import json
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from ..db import utc_now_iso
from ..dependencies import AppContainer, get_container
from ..models import ExtensionCreate, ExtensionResponse, ExtensionUpdate

router = APIRouter(prefix="/api/v1/extensions", tags=["Extensions (MCP / Sandbox / Compute)"])


def _row_to_ext(row: dict) -> ExtensionResponse:
    return ExtensionResponse(
        id=row["id"],
        kind=row["kind"],
        name=row["name"],
        description=row["description"],
        endpoint=row["endpoint"],
        enabled=bool(row["enabled"]),
        config=json.loads(row["config_json"] or "{}"),
        health_status=row["health_status"],
        last_checked_at=row["last_checked_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.get("", response_model=list[ExtensionResponse])
def list_extensions(kind: Optional[str] = None, container: AppContainer = Depends(get_container)):
    if kind:
        rows = container.db.fetchall(
            "SELECT * FROM extensions WHERE kind = ? ORDER BY created_at DESC",
            (kind,),
        )
    else:
        rows = container.db.fetchall("SELECT * FROM extensions ORDER BY kind ASC, created_at DESC")
    return [_row_to_ext(r) for r in rows]


@router.post("", response_model=ExtensionResponse, status_code=201)
def create_extension(body: ExtensionCreate, container: AppContainer = Depends(get_container)):
    try:
        normalized_cfg = container.extensions.validate(body.kind, body.endpoint, body.config)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    ext_id = f"ext_{body.kind}_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    container.db.execute(
        """
        INSERT INTO extensions(
            id, kind, name, description, endpoint, enabled, config_json,
            health_status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'configured', ?, ?)
        """,
        (
            ext_id,
            body.kind,
            body.name,
            body.description,
            body.endpoint,
            1 if body.enabled else 0,
            json.dumps(normalized_cfg),
            now,
            now,
        ),
    )
    row = container.db.fetchone("SELECT * FROM extensions WHERE id = ?", (ext_id,))
    assert row is not None
    return _row_to_ext(row)


@router.put("/{ext_id}", response_model=ExtensionResponse)
def update_extension(ext_id: str, body: ExtensionUpdate, container: AppContainer = Depends(get_container)):
    row = container.db.fetchone("SELECT * FROM extensions WHERE id = ?", (ext_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Extension not found")

    endpoint = body.endpoint if body.endpoint is not None else row["endpoint"]
    raw_cfg = body.config if body.config is not None else json.loads(row["config_json"] or "{}")
    try:
        normalized_cfg = container.extensions.validate(row["kind"], endpoint, raw_cfg)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    name = body.name if body.name is not None else row["name"]
    description = body.description if body.description is not None else row["description"]
    enabled = int(body.enabled) if body.enabled is not None else row["enabled"]
    now = utc_now_iso()

    container.db.execute(
        """
        UPDATE extensions
        SET name = ?, description = ?, endpoint = ?, enabled = ?, config_json = ?, updated_at = ?
        WHERE id = ?
        """,
        (name, description, endpoint, enabled, json.dumps(normalized_cfg), now, ext_id),
    )
    updated = container.db.fetchone("SELECT * FROM extensions WHERE id = ?", (ext_id,))
    assert updated is not None
    return _row_to_ext(updated)


@router.delete("/{ext_id}", status_code=204)
def delete_extension(ext_id: str, container: AppContainer = Depends(get_container)):
    row = container.db.fetchone("SELECT id FROM extensions WHERE id = ?", (ext_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Extension not found")
    container.db.execute("DELETE FROM extensions WHERE id = ?", (ext_id,))
    return None


@router.post("/{ext_id}/test")
async def test_extension(ext_id: str, container: AppContainer = Depends(get_container)):
    try:
        return await container.extensions.probe(ext_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
