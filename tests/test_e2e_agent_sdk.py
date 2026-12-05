import asyncio
import hashlib
import socket
import threading
import time
from pathlib import Path

import httpx
import uvicorn

from app.config import Settings
from app.main import create_app
from demo_agent import build_agent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_e2e_live_server_and_demo_agent_sdk(tmp_path: Path):
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"

    cfg = Settings()
    cfg.data_dir = tmp_path / "e2e_data"
    cfg.db_path = tmp_path / "e2e_data" / "e2e.db"
    cfg.upload_dir = tmp_path / "e2e_data" / "uploads"
    cfg.ensure_dirs()
    app = create_app(cfg)

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait for server startup
    for _ in range(40):
        try:
            if httpx.get(f"{base_url}/api/v1/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    async def scenario():
        async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as hc:
            key = (await hc.post("/api/v1/keys", json={"name": "E2E Demo Key"})).json()
            session = (
                await hc.post("/api/v1/sessions", json={"title": "E2E Chat", "agent_key_id": key["id"]})
            ).json()

            agent = build_agent(base_url, key["plaintext_key"], "e2e-agent")
            agent_task = asyncio.create_task(agent.run_forever(reconnect_delay=0.2))
            try:
                # Wait until key is online
                for _ in range(30):
                    keys = (await hc.get("/api/v1/keys")).json()
                    if keys and keys[0]["online"]:
                        break
                    await asyncio.sleep(0.1)
                assert keys[0]["online"] is True

                # Trigger /all (streaming text + PNG + ZIP)
                sent = (
                    await hc.post(
                        f"/api/v1/sessions/{session['id']}/messages",
                        json={"content": "/all 生成可视化图表和打包压缩包"},
                    )
                ).json()
                task_id = sent["task"]["id"]

                final_task = None
                for _ in range(60):
                    t = (await hc.get(f"/api/v1/tasks/{task_id}")).json()
                    if t["status"] == "completed":
                        final_task = t
                        break
                    await asyncio.sleep(0.15)

                assert final_task is not None, "Task did not complete in time"
                assert "metrics_chart.png" in final_task["output_text"]
                assert "task_artifacts.zip" in final_task["output_text"]
                assert len(final_task["output_files"]) == 2

                # Download both files and verify SHA-256 integrity
                for fmeta in final_task["output_files"]:
                    dl = await hc.get(fmeta["download_url"])
                    assert dl.status_code == 200
                    assert hashlib.sha256(dl.content).hexdigest() == fmeta["sha256"]
            finally:
                agent.stop()
                agent_task.cancel()
                try:
                    await agent_task
                except asyncio.CancelledError:
                    pass

    try:
        asyncio.run(scenario())
    finally:
        server.should_exit = True
        thread.join(timeout=3)
