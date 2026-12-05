import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "agent_sdk"))
sys.path.insert(0, str(REPO_ROOT / "examples"))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture()
def app_instance(tmp_path: Path):
    cfg = Settings()
    cfg.data_dir = tmp_path / "data"
    cfg.db_path = tmp_path / "data" / "test_agent_nexus.db"
    cfg.upload_dir = tmp_path / "data" / "uploads"
    cfg.ensure_dirs()
    return create_app(cfg)


@pytest.fixture()
def client(app_instance):
    with TestClient(app_instance) as c:
        yield c
