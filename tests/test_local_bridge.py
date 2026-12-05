import asyncio
import hashlib
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import uvicorn

from agent_nexus_sdk.bridge import (
    LocalBridgeDaemon,
    local_send_reply,
    local_send_status,
    local_send_token,
    local_wait_task,
)
from app.config import Settings
from app.main import create_app
from demo_agent import make_demo_png, make_demo_zip


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _start_test_server(tmp_path: Path):
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    cfg = Settings()
    cfg.data_dir = tmp_path / "srv_data"
    cfg.db_path = tmp_path / "srv_data" / "bridge.db"
    cfg.upload_dir = tmp_path / "srv_data" / "uploads"
    cfg.ensure_dirs()
    app = create_app(cfg)

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    for _ in range(40):
        try:
            if httpx.get(f"{base_url}/api/v1/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    return server, thread, base_url


def test_local_bridge_daemon_wait_stream_and_multimodal_reply(tmp_path: Path):
    """E2E: Daemon listens to central server, downloads input attachment, local Agent waits and replies with tokens + PNG + ZIP."""
    server, thread, base_url = _start_test_server(tmp_path)

    try:
        key = httpx.post(f"{base_url}/api/v1/keys", json={"name": "Bridge-Daemon-Key"}).json()
        session = httpx.post(
            f"{base_url}/api/v1/sessions",
            json={"title": "Bridge Chat", "agent_key_id": key["id"]},
        ).json()

        # User uploads an input attachment
        in_bytes = b"log line 1\nlog line 2\n"
        uploaded_in = httpx.post(
            f"{base_url}/api/v1/files/upload",
            files={"file": ("app.log", in_bytes, "text/plain")},
        ).json()

        # Prepare local output files produced by the external local Agent
        out_png = tmp_path / "local_chart.png"
        out_zip = tmp_path / "local_bundle.zip"
        png_bytes = make_demo_png(64, 64)
        zip_bytes = make_demo_zip("from local bridge", {})
        out_png.write_bytes(png_bytes)
        out_zip.write_bytes(zip_bytes)

        async def run_scenario():
            daemon = LocalBridgeDaemon(
                server_url=base_url,
                api_key=key["plaintext_key"],
                local_port=0,
                workdir=tmp_path / "bridge_work",
            )
            local_port = await daemon.start_ipc_server()
            agent_task = asyncio.create_task(daemon.agent.run_forever(reconnect_delay=0.2))
            try:
                # Wait until online
                for _ in range(30):
                    ks = httpx.get(f"{base_url}/api/v1/keys").json()
                    if ks[0]["online"]:
                        break
                    await asyncio.sleep(0.1)
                assert ks[0]["online"] is True

                # External local agent starts blocking wait in a worker thread
                wait_future = asyncio.to_thread(local_wait_task, local_port, 10.0)
                await asyncio.sleep(0.15)

                # User sends message with input attachment
                sent = httpx.post(
                    f"{base_url}/api/v1/sessions/{session['id']}/messages",
                    json={"content": "请本地 Agent 处理日志并回传图表与压缩包", "attachment_ids": [uploaded_in["id"]]},
                ).json()
                task_id = sent["task"]["id"]

                # Local agent receives task from blocking wait
                local_task = await wait_future
                assert local_task is not None
                assert local_task["task_id"] == task_id
                assert len(local_task["input_attachments"]) == 1
                downloaded_path = Path(local_task["input_attachments"][0]["local_path"])
                assert downloaded_path.exists()
                assert downloaded_path.read_bytes() == in_bytes

                # Also persisted to local inbox JSON
                assert (tmp_path / "bridge_work" / "inbox" / f"{task_id}.json").exists()

                # Local agent emits status, streaming tokens, and replies with PNG + ZIP
                await asyncio.to_thread(local_send_status, task_id, "本地 Agent 正在分析...", local_port)
                await asyncio.to_thread(local_send_token, task_id, "本地处理中...", local_port)
                await asyncio.to_thread(local_send_token, task_id, "已完成！", local_port)
                reply_res = await asyncio.to_thread(
                    local_send_reply,
                    task_id,
                    "本地处理中...已完成！",
                    [str(out_png), str(out_zip)],
                    local_port,
                )
                assert reply_res["ok"] is True
                assert len(reply_res["uploaded_file_ids"]) == 2

                # Verify task completed on central server with matching SHA-256
                final_task = None
                for _ in range(40):
                    t = httpx.get(f"{base_url}/api/v1/tasks/{task_id}").json()
                    if t["status"] == "completed":
                        final_task = t
                        break
                    await asyncio.sleep(0.1)

                assert final_task is not None
                assert final_task["output_text"] == "本地处理中...已完成！"
                assert len(final_task["output_files"]) == 2
                hashes = {f["sha256"] for f in final_task["output_files"]}
                assert hashlib.sha256(png_bytes).hexdigest() in hashes
                assert hashlib.sha256(zip_bytes).hexdigest() in hashes
            finally:
                await daemon.shutdown()
                agent_task.cancel()
                try:
                    await agent_task
                except asyncio.CancelledError:
                    pass

        asyncio.run(run_scenario())
    finally:
        server.should_exit = True
        thread.join(timeout=3)


def test_local_bridge_stdio_jsonl_subprocess(tmp_path: Path):
    """E2E: Spawn local_bridge.py stdio as a real subprocess, read task JSONL from stdout, write reply to stdin."""
    server, thread, base_url = _start_test_server(tmp_path)
    repo_root = Path(__file__).resolve().parents[1]
    script_path = repo_root / "examples" / "local_bridge.py"

    out_png = tmp_path / "stdio_out.png"
    png_bytes = make_demo_png(32, 32)
    out_png.write_bytes(png_bytes)

    proc = None
    try:
        key = httpx.post(f"{base_url}/api/v1/keys", json={"name": "Stdio-Key"}).json()
        session = httpx.post(
            f"{base_url}/api/v1/sessions",
            json={"title": "Stdio Chat", "agent_key_id": key["id"]},
        ).json()

        proc = subprocess.Popen(
            [
                sys.executable,
                str(script_path),
                "stdio",
                "--server",
                base_url,
                "--key",
                key["plaintext_key"],
                "--workdir",
                str(tmp_path / "stdio_work"),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        assert proc.stdin is not None and proc.stdout is not None

        ready_line = proc.stdout.readline()
        assert json.loads(ready_line)["event"] == "bridge.ready"

        # Wait until online
        for _ in range(40):
            ks = httpx.get(f"{base_url}/api/v1/keys").json()
            if ks[0]["online"]:
                break
            time.sleep(0.1)
        assert ks[0]["online"] is True

        sent = httpx.post(
            f"{base_url}/api/v1/sessions/{session['id']}/messages",
            json={"content": "hello stdio bridge"},
        ).json()
        task_id = sent["task"]["id"]

        assign_ev = json.loads(proc.stdout.readline())
        assert assign_ev["event"] == "task.assign"
        assert assign_ev["task"]["task_id"] == task_id

        # Local agent writes streaming token + reply with PNG to stdin
        proc.stdin.write(json.dumps({"cmd": "token", "task_id": task_id, "delta": "Stdio 回复成功"}) + "\n")
        proc.stdin.write(
            json.dumps(
                {"cmd": "reply", "task_id": task_id, "content": "Stdio 回复成功", "files": [str(out_png)]}
            )
            + "\n"
        )
        proc.stdin.flush()

        replied_ev = json.loads(proc.stdout.readline())
        assert replied_ev["event"] == "task.replied"
        assert replied_ev["task_id"] == task_id

        final_task = None
        for _ in range(40):
            t = httpx.get(f"{base_url}/api/v1/tasks/{task_id}").json()
            if t["status"] == "completed":
                final_task = t
                break
            time.sleep(0.1)

        assert final_task is not None
        assert final_task["output_text"] == "Stdio 回复成功"
        assert len(final_task["output_files"]) == 1
        assert final_task["output_files"][0]["sha256"] == hashlib.sha256(png_bytes).hexdigest()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        server.should_exit = True
        thread.join(timeout=3)
