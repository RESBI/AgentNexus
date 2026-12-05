from demo_agent import make_demo_png, make_demo_zip


def test_ws_task_dispatch_streaming_and_multimodal_files(client):
    key = client.post("/api/v1/keys", json={"name": "Worker-1"}).json()
    key_id = key["id"]
    api_key = key["plaintext_key"]

    session = client.post("/api/v1/sessions", json={"title": "Demo Chat", "agent_key_id": key_id}).json()
    session_id = session["id"]

    with client.websocket_connect(f"/ws/agent?api_key={api_key}") as agent_ws:
        agent_ws.receive_json()  # server.welcome
        with client.websocket_connect(f"/ws/client/{session_id}") as client_ws:
            send_resp = client.post(
                f"/api/v1/sessions/{session_id}/messages",
                json={"content": "请生成图表和压缩包"},
            )
            assert send_resp.status_code == 201
            task_id = send_resp.json()["task"]["id"]

            # Agent receives task.assign
            assign = agent_ws.receive_json()
            assert assign["type"] == "task.assign"
            assert assign["payload"]["task_id"] == task_id

            # Agent streams two tokens
            agent_ws.send_json({"type": "task.token", "payload": {"task_id": task_id, "delta": "你好，", "seq": 1}})
            agent_ws.send_json({"type": "task.token", "payload": {"task_id": task_id, "delta": "结果如下！", "seq": 2}})

            # Agent uploads PNG and ZIP files
            f_png = client.post(
                "/api/v1/files/upload",
                headers={"X-Agent-Key": api_key},
                files={"file": ("plot.png", make_demo_png(32, 32), "image/png")},
            ).json()
            f_zip = client.post(
                "/api/v1/files/upload",
                headers={"X-Agent-Key": api_key},
                files={"file": ("result.zip", make_demo_zip("p", {}), "application/zip")},
            ).json()

            # Agent completes task with both files
            agent_ws.send_json(
                {
                    "type": "task.complete",
                    "payload": {
                        "task_id": task_id,
                        "content": "你好，结果如下！",
                        "attachments": [f_png["id"], f_zip["id"]],
                    },
                }
            )

            # Drain client WS until task.complete
            tokens = []
            completed_event = None
            for _ in range(10):
                ev = client_ws.receive_json()
                if ev["type"] == "task.token":
                    tokens.append(ev["payload"]["delta"])
                elif ev["type"] == "task.complete":
                    completed_event = ev["payload"]
                    break

            assert "".join(tokens) == "你好，结果如下！"
            assert completed_event is not None
            assert len(completed_event["attachments"]) == 2

    # Verify DB persistence of messages & attachments
    msgs = client.get(f"/api/v1/sessions/{session_id}/messages").json()
    assert len(msgs) == 2
    assert msgs[1]["role"] == "assistant"
    assert msgs[1]["content"] == "你好，结果如下！"
    assert len(msgs[1]["attachments"]) == 2


def test_offline_queue_http_pull_and_cancel(client):
    key = client.post("/api/v1/keys", json={"name": "HTTP-Worker"}).json()
    key_id = key["id"]
    api_key = key["plaintext_key"]

    sess = client.post("/api/v1/sessions", json={"title": "Offline Queue", "agent_key_id": key_id}).json()
    sid = sess["id"]

    # Task 1 queued while agent is offline
    r1 = client.post(f"/api/v1/sessions/{sid}/messages", json={"content": "Task 1"}).json()
    t1_id = r1["task"]["id"]
    assert r1["task"]["status"] == "queued"

    # Pull via HTTP fallback
    pulled = client.get("/api/v1/agent/tasks/pull", headers={"X-Agent-Key": api_key}).json()
    assert pulled["task"]["task_id"] == t1_id

    client.post(
        f"/api/v1/agent/tasks/{t1_id}/token",
        headers={"X-Agent-Key": api_key},
        json={"delta": "HTTP streaming ok", "seq": 1},
    )
    done = client.post(
        f"/api/v1/agent/tasks/{t1_id}/complete",
        headers={"X-Agent-Key": api_key},
        json={"content": "HTTP streaming ok", "attachments": []},
    ).json()
    assert done["status"] == "completed"

    # Task 2 cancelled before pickup
    r2 = client.post(f"/api/v1/sessions/{sid}/messages", json={"content": "Task 2"}).json()
    t2_id = r2["task"]["id"]
    cancelled = client.post(f"/api/v1/tasks/{t2_id}/cancel").json()
    assert cancelled["status"] == "cancelled"
