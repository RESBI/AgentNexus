from starlette.websockets import WebSocketDisconnect


def test_create_list_rotate_revoke_agent_key(client):
    # Create key -> plaintext returned once
    resp = client.post(
        "/api/v1/keys",
        json={"name": "Alpha Agent", "description": "Primary worker", "allowed_extensions": ["mcp", "sandbox"]},
    )
    assert resp.status_code == 201
    created = resp.json()
    assert created["plaintext_key"].startswith("an_live_")
    assert created["status"] == "active"
    assert created["online"] is False
    key_id = created["id"]
    first_key = created["plaintext_key"]

    # List keys must NOT expose plaintext_key
    list_resp = client.get("/api/v1/keys")
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    assert "plaintext_key" not in items[0]
    assert items[0]["key_prefix"] == first_key[:16]

    # Connect via WebSocket with valid key -> online=True
    with client.websocket_connect(f"/ws/agent?api_key={first_key}") as ws:
        welcome = ws.receive_json()
        assert welcome["type"] == "server.welcome"
        assert welcome["payload"]["key_id"] == key_id

        online_list = client.get("/api/v1/keys").json()
        assert online_list[0]["online"] is True

    # After disconnect -> online=False
    offline_list = client.get("/api/v1/keys").json()
    assert offline_list[0]["online"] is False

    # Rotate key -> old key rejected, new key accepted
    rot = client.post(f"/api/v1/keys/{key_id}/rotate")
    assert rot.status_code == 200
    second_key = rot.json()["plaintext_key"]
    assert second_key != first_key

    old_pull = client.get("/api/v1/agent/tasks/pull", headers={"X-Agent-Key": first_key})
    assert old_pull.status_code == 401
    new_pull = client.get("/api/v1/agent/tasks/pull", headers={"X-Agent-Key": second_key})
    assert new_pull.status_code == 200

    # Revoke key -> rejected over HTTP and WS
    rev = client.post(f"/api/v1/keys/{key_id}/revoke")
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"
    assert client.get("/api/v1/agent/tasks/pull", headers={"X-Agent-Key": second_key}).status_code == 401

    try:
        with client.websocket_connect(f"/ws/agent?api_key={second_key}") as ws:
            ws.receive_json()
        assert False, "Expected revoked key WebSocket to be rejected"
    except WebSocketDisconnect as exc:
        assert exc.code == 4001
