def test_config_and_three_domain_extensions(client):
    # Config persistence
    cfg0 = client.get("/api/v1/config").json()
    assert cfg0["default_timeout_sec"] == 300
    cfg1 = client.put("/api/v1/config", json={"server_name": "My Lab Hub", "default_timeout_sec": 120}).json()
    assert cfg1["server_name"] == "My Lab Hub"
    assert cfg1["default_timeout_sec"] == 120

    # Register MCP, Sandbox, and Compute extensions
    mcp = client.post(
        "/api/v1/extensions",
        json={
            "kind": "mcp",
            "name": "Local Filesystem MCP",
            "endpoint": "http://localhost:9001/sse",
            "config": {"transport": "sse", "allowed_tools": ["read_file", "list_dir"]},
        },
    ).json()
    sbx = client.post(
        "/api/v1/extensions",
        json={
            "kind": "sandbox",
            "name": "Python Docker Sandbox",
            "config": {"runtime": "docker", "cpu_limit": 2.0, "memory_mb": 1024, "network_enabled": False},
        },
    ).json()
    cmp_ext = client.post(
        "/api/v1/extensions",
        json={
            "kind": "compute",
            "name": "GPU Cluster A100",
            "endpoint": "ray://10.0.0.5:10001",
            "config": {"backend": "ray", "accelerator": "nvidia-a100", "gpu_count": 2},
        },
    ).json()

    # Probe all three extensions
    for ext in (mcp, sbx, cmp_ext):
        probe = client.post(f"/api/v1/extensions/{ext['id']}/test")
        assert probe.status_code == 200
        assert probe.json()["status"] == "configured"

    # Verify task assignment injects enabled extensions
    key = client.post("/api/v1/keys", json={"name": "Ext-Agent"}).json()
    sess = client.post("/api/v1/sessions", json={"title": "Ext Session", "agent_key_id": key["id"]}).json()
    res = client.post(f"/api/v1/sessions/{sess['id']}/messages", json={"content": "Use tools"}).json()
    ext_ctx = res["task"]["extensions"]
    assert len(ext_ctx["mcp"]) == 1
    assert len(ext_ctx["sandbox"]) == 1
    assert len(ext_ctx["compute"]) == 1
