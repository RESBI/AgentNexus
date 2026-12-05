from typing import Optional

from fastapi import Header, HTTPException, Request

from .db import Database
from .extensions import ExtensionRegistry
from .security import hash_agent_key, verify_agent_key_hash
from .storage import FileStorage
from .task_manager import TaskManager


class AppContainer:
    """Dependency container attached to FastAPI app.state."""

    def __init__(self, db: Database, storage: FileStorage, extensions: ExtensionRegistry, tasks: TaskManager) -> None:
        self.db = db
        self.storage = storage
        self.extensions = extensions
        self.tasks = tasks


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def authenticate_agent_key_value(db: Database, raw_key: Optional[str]) -> Optional[dict]:
    if not raw_key:
        return None
    key_hash = hash_agent_key(raw_key.strip())
    row = db.fetchone("SELECT * FROM agent_keys WHERE key_hash = ?", (key_hash,))
    if not row or row["status"] != "active":
        return None
    if not verify_agent_key_hash(raw_key.strip(), row["key_hash"]):
        return None
    return row


def require_agent_key(
    request: Request,
    x_agent_key: Optional[str] = Header(default=None, alias="X-Agent-Key"),
) -> dict:
    container = get_container(request)
    row = authenticate_agent_key_value(container.db, x_agent_key)
    if not row:
        raise HTTPException(status_code=401, detail="Invalid or revoked X-Agent-Key")
    return row
