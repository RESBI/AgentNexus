import os
from pathlib import Path


class Settings:
    """Server runtime settings driven by environment variables."""

    def __init__(self) -> None:
        base_dir = Path(os.getenv("AGENT_NEXUS_DATA_DIR", "./data")).resolve()
        self.data_dir: Path = base_dir
        self.db_path: Path = Path(os.getenv("AGENT_NEXUS_DB_PATH", str(base_dir / "agent_nexus.db"))).resolve()
        self.upload_dir: Path = Path(os.getenv("AGENT_NEXUS_UPLOAD_DIR", str(base_dir / "uploads"))).resolve()
        self.cors_origins: list[str] = [
            o.strip()
            for o in os.getenv("AGENT_NEXUS_CORS_ORIGINS", "*").split(",")
            if o.strip()
        ]
        self.host: str = os.getenv("AGENT_NEXUS_HOST", "0.0.0.0")
        self.port: int = int(os.getenv("AGENT_NEXUS_PORT", "8000"))

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
