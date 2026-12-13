from fastapi.testclient import TestClient

from app.desktop import state


def test_close_action_defaults_to_ask(client: TestClient) -> None:
    assert client.get("/api/app/settings").json() == {"close_action": "ask"}


def test_close_action_roundtrip(client: TestClient) -> None:
    assert client.put("/api/app/settings", json={"close_action": "tray"}).status_code == 200
    assert client.get("/api/app/settings").json()["close_action"] == "tray"


def test_close_action_rejects_unknown(client: TestClient) -> None:
    assert client.put("/api/app/settings", json={"close_action": "explode"}).status_code == 422


def test_health_reports_not_desktop(client: TestClient) -> None:
    assert client.get("/api/system/health").json()["desktop"] is False


def test_desktop_show_calls_shell(client: TestClient) -> None:
    calls: list[str] = []

    class FakeShell:
        def show_window(self) -> None:
            calls.append("show")

    assert client.post("/api/desktop/show").json() == {"shown": False}
    state.shell = FakeShell()
    try:
        assert client.post("/api/desktop/show").json() == {"shown": True}
    finally:
        state.shell = None
    assert calls == ["show"]
