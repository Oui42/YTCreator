from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    assert client.get("/api/system/health").json()["status"] == "ok"


def test_ai_status_without_ollama(client: TestClient) -> None:
    data = client.get("/api/system/ai").json()
    assert data["ollama"]["running"] is False
    assert data["recommended_id"] == "mid_gpu"
    assert data["profile_is_auto"] is True
    assert {r["role"] for r in data["roles"]} == {"fast", "main", "writer", "embed", "vision"}
    assert [r["role"] for r in data["roles"] if r["optional"]] == ["vision"]
    assert all(r["installed"] is False for r in data["roles"])


def test_ai_config_roundtrip(client: TestClient) -> None:
    r = client.put("/api/system/ai", json={"profile_id": "basic", "role_models": {"writer": "bielik:11b"}})
    assert r.status_code == 200
    data = client.get("/api/system/ai").json()
    assert data["profile_id"] == "basic"
    assert data["profile_is_auto"] is False
    writer = next(x for x in data["roles"] if x["role"] == "writer")
    assert writer["model"] == "bielik:11b" and writer["custom"] is True

    client.put("/api/system/ai", json={"profile_id": None, "role_models": {}})
    data = client.get("/api/system/ai").json()
    assert data["profile_id"] == "mid_gpu" and data["profile_is_auto"] is True


def test_ai_config_rejects_unknown_profile(client: TestClient) -> None:
    assert client.put("/api/system/ai", json={"profile_id": "nope"}).status_code == 422


def test_unknown_api_path_is_404(client: TestClient) -> None:
    assert client.get("/api/nope").status_code == 404
