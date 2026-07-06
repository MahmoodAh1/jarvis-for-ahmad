"""API server: REST endpoints, WebSocket chat, confirmation routing."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from assistant.config.loader import load_settings
from assistant.core.events.bus import EventBus
from assistant.server.app import create_app
from assistant.server.hub import ClientHub

REPO_CONFIG = Path(__file__).resolve().parents[2] / "config"


class FakeOrchestrator:
    def __init__(self, reply: str = "Hello from Jarvis.") -> None:
        self._reply = reply
        self.turns: list[str] = []

    async def stream_turn(self, text: str) -> AsyncIterator[str]:
        self.turns.append(text)
        for word in self._reply.split(" "):
            yield word + " "


class FakeUsage:
    def today(self):
        from assistant.llm.usage import UsageSummary

        return UsageSummary(calls=3, input_tokens=100, output_tokens=20, cost_usd=0.0)


@pytest.fixture
async def app_client(tmp_path: Path):
    settings = load_settings(config_dir=REPO_CONFIG)
    bus = EventBus()
    hub = ClientHub(bus)
    from assistant.tools import ToolRegistry, register_builtin_tools

    tools = ToolRegistry()
    register_builtin_tools(tools, FakeUsage())  # type: ignore[arg-type]
    app = create_app(
        settings=settings,
        orchestrator=FakeOrchestrator(),  # type: ignore[arg-type]
        hub=hub,
        usage=FakeUsage(),  # type: ignore[arg-type]
        tools=tools,
        memory=None,
        plugins=None,
        uploads_dir=tmp_path / "uploads",
    )
    yield TestClient(app), hub
    hub.close()
    await bus.stop()


async def test_health(app_client) -> None:
    client, _ = app_client
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


async def test_rest_endpoints(app_client) -> None:
    client, _ = app_client
    assert client.get("/api/usage").json()["calls"] == 3
    tools = client.get("/api/tools").json()
    assert any(t["name"] == "system.time" for t in tools)
    assert client.get("/api/memory").json() == []
    assert client.get("/api/plugins").json() == []
    settings = client.get("/api/settings").json()
    assert "chat" in settings["models"]


async def test_upload(app_client, tmp_path: Path) -> None:
    client, _ = app_client
    resp = client.post(
        "/api/upload", files={"file": ("note.txt", b"hello", "text/plain")}
    )
    body = resp.json()
    assert body["size"] == 5
    assert body["name"] == "note.txt"


async def test_websocket_chat_streams(app_client) -> None:
    client, _ = app_client
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "chat", "text": "hi"})
        assert ws.receive_json()["type"] == "chat.start"
        deltas = ""
        while True:
            msg = ws.receive_json()
            if msg["type"] == "chat.delta":
                deltas += msg["text"]
            elif msg["type"] == "chat.done":
                break
        assert "Hello from Jarvis." in deltas


async def test_websocket_ping(app_client) -> None:
    client, _ = app_client
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()  # ready
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
