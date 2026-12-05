from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings, settings as default_settings
from .db import Database
from .dependencies import AppContainer
from .extensions import ExtensionRegistry
from .routers import extensions, files, keys, sessions, settings as settings_router, tasks, ws
from .storage import FileStorage
from .task_manager import TaskManager


def create_app(custom_settings: Optional[Settings] = None) -> FastAPI:
    cfg = custom_settings or default_settings
    cfg.ensure_dirs()

    db = Database(Path(cfg.db_path))
    storage = FileStorage(Path(cfg.upload_dir), db)
    ext_registry = ExtensionRegistry(db)
    task_mgr = TaskManager(db, storage, ext_registry)

    app = FastAPI(
        title="AgentNexus Central Server",
        version="1.0.0",
        description="Distributed Agent Task Dispatch & Multimodal Chatting Hub",
    )
    app.state.container = AppContainer(db=db, storage=storage, extensions=ext_registry, tasks=task_mgr)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(keys.router)
    app.include_router(sessions.router)
    app.include_router(tasks.router)
    app.include_router(files.router)
    app.include_router(settings_router.router)
    app.include_router(extensions.router)
    app.include_router(ws.router)

    @app.get("/api/v1/health", tags=["Health"])
    def health():
        return {"status": "ok", "service": "agent-nexus-server", "version": "1.0.0"}

    return app


app = create_app()
