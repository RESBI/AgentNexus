from typing import Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..dependencies import AppContainer, authenticate_agent_key_value, get_container
from ..models import FileMeta

router = APIRouter(prefix="/api/v1/files", tags=["Files"])


@router.post("/upload", response_model=FileMeta, status_code=201)
async def upload_file(
    file: UploadFile = File(...),
    x_agent_key: Optional[str] = Header(default=None, alias="X-Agent-Key"),
    container: AppContainer = Depends(get_container),
):
    uploaded_by = "user"
    if x_agent_key is not None:
        key_row = authenticate_agent_key_value(container.db, x_agent_key)
        if not key_row:
            raise HTTPException(status_code=401, detail="Invalid or revoked X-Agent-Key")
        uploaded_by = f"agent:{key_row['id']}"
    return await container.storage.save_upload(file, uploaded_by=uploaded_by)


@router.get("/{file_id}", response_model=FileMeta)
def get_file_metadata(file_id: str, container: AppContainer = Depends(get_container)):
    meta = container.storage.get_meta(file_id)
    if not meta:
        raise HTTPException(status_code=404, detail="File not found")
    return meta


@router.get("/{file_id}/download")
def download_file(file_id: str, inline: bool = False, container: AppContainer = Depends(get_container)):
    disk_path, meta = container.storage.get_disk_path(file_id)
    disposition = "inline" if (inline or meta.is_image) else "attachment"
    return FileResponse(
        path=str(disk_path),
        media_type=meta.mime_type,
        filename=meta.original_name,
        headers={
            "Content-Disposition": f'{disposition}; filename="{meta.original_name}"',
            "X-File-SHA256": meta.sha256,
        },
    )
