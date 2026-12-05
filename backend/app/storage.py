import hashlib
import mimetypes
import re
import uuid
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, UploadFile

from .db import Database, utc_now_iso
from .models import FileMeta

SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]+")


def sanitize_filename(filename: str) -> str:
    base = Path(filename or "unnamed.bin").name
    cleaned = SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or "file.bin"


class FileStorage:
    """Safe local disk storage with SHA-256 verification and size limits."""

    def __init__(self, upload_dir: Path, db: Database) -> None:
        self.upload_dir = upload_dir
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.db = db

    async def save_upload(self, upload: UploadFile, uploaded_by: str = "user") -> FileMeta:
        cfg = self.db.get_config()
        max_bytes = int(cfg.get("max_upload_mb", 50)) * 1024 * 1024

        raw_name = upload.filename or "attachment.bin"
        safe_name = sanitize_filename(raw_name)
        file_id = f"fil_{uuid.uuid4().hex[:16]}"
        ext = Path(safe_name).suffix.lower()
        disk_name = f"{file_id}{ext}"
        dest = (self.upload_dir / disk_name).resolve()

        # Guard against any path traversal
        if self.upload_dir.resolve() not in dest.parents:
            raise HTTPException(status_code=400, detail="Invalid file path")

        hasher = hashlib.sha256()
        total_size = 0
        try:
            with dest.open("wb") as out:
                while True:
                    chunk = await upload.read(65536)
                    if not chunk:
                        break
                    total_size += len(chunk)
                    if total_size > max_bytes:
                        out.close()
                        dest.unlink(missing_ok=True)
                        raise HTTPException(
                            status_code=413,
                            detail=f"File exceeds maximum allowed size of {cfg.get('max_upload_mb', 50)} MB",
                        )
                    hasher.update(chunk)
                    out.write(chunk)
        except HTTPException:
            raise
        except Exception as exc:
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail=f"Failed to store file: {exc}") from exc

        mime_type = upload.content_type or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
        sha256 = hasher.hexdigest()
        now = utc_now_iso()

        self.db.execute(
            """
            INSERT INTO files(id, original_name, storage_path, mime_type, size_bytes, sha256, uploaded_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (file_id, safe_name, str(dest), mime_type, total_size, sha256, uploaded_by, now),
        )
        return self._row_to_meta(
            {
                "id": file_id,
                "original_name": safe_name,
                "mime_type": mime_type,
                "size_bytes": total_size,
                "sha256": sha256,
                "uploaded_by": uploaded_by,
                "created_at": now,
            }
        )

    def get_meta(self, file_id: str) -> Optional[FileMeta]:
        row = self.db.fetchone("SELECT * FROM files WHERE id = ?", (file_id,))
        return self._row_to_meta(row) if row else None

    def get_many(self, file_ids: list[str]) -> list[FileMeta]:
        result: list[FileMeta] = []
        for fid in file_ids:
            meta = self.get_meta(fid)
            if meta is not None:
                result.append(meta)
        return result

    def get_disk_path(self, file_id: str) -> tuple[Path, FileMeta]:
        row = self.db.fetchone("SELECT * FROM files WHERE id = ?", (file_id,))
        if not row:
            raise HTTPException(status_code=404, detail="File not found")
        path = Path(row["storage_path"])
        if not path.exists():
            raise HTTPException(status_code=404, detail="Stored file missing on disk")
        return path, self._row_to_meta(row)

    @staticmethod
    def _row_to_meta(row: dict) -> FileMeta:
        mime = row["mime_type"]
        return FileMeta(
            id=row["id"],
            original_name=row["original_name"],
            mime_type=mime,
            size_bytes=row["size_bytes"],
            sha256=row["sha256"],
            is_image=mime.startswith("image/"),
            uploaded_by=row["uploaded_by"],
            download_url=f"/api/v1/files/{row['id']}/download",
            created_at=row["created_at"],
        )
