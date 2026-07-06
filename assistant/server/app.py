"""FastAPI application: REST endpoints + the chat WebSocket.

The WebSocket carries the live conversation (client sends text, server streams
reply deltas) plus forwarded bus events and confirmation prompts. REST covers
memory, plugins, tools, usage, settings, and file uploads for drag-and-drop.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from assistant.server.hub import ClientHub

if TYPE_CHECKING:
    from assistant.brain.orchestrator import Orchestrator
    from assistant.config.settings import AppSettings
    from assistant.llm.usage import UsageTracker
    from assistant.memory.manager import MemoryManager
    from assistant.plugins.manager import PluginManager
    from assistant.tools.registry import ToolRegistry


def create_app(
    *,
    settings: AppSettings,
    orchestrator: Orchestrator,
    hub: ClientHub,
    usage: UsageTracker,
    tools: ToolRegistry,
    memory: MemoryManager | None,
    plugins: PluginManager | None,
    uploads_dir: Any,
) -> FastAPI:
    app = FastAPI(title="Jarvis", version="0.1.0")
    # The desktop UI (Tauri/localhost dev) is a trusted local origin.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "name": settings.app.name, "profile": settings.app.profile}

    @app.get("/api/usage")
    async def get_usage() -> dict[str, Any]:
        s = usage.today()
        return {
            "calls": s.calls,
            "input_tokens": s.input_tokens,
            "output_tokens": s.output_tokens,
            "cost_usd": round(s.cost_usd, 4),
        }

    @app.get("/api/tools")
    async def get_tools() -> list[dict[str, Any]]:
        return [
            {"name": spec.name, "description": spec.description, "tier": spec.tier.name}
            for spec in tools.specs()
        ]

    @app.get("/api/memory")
    async def get_memory() -> list[dict[str, Any]]:
        if memory is None:
            return []
        records = await memory.list_recent(100)
        return [
            {
                "id": str(r.id),
                "type": r.type.value,
                "content": r.content,
                "importance": r.importance,
                "created_at": r.created_at.isoformat(),
            }
            for r in records
        ]

    @app.get("/api/plugins")
    async def get_plugins() -> list[dict[str, Any]]:
        if plugins is None:
            return []
        return [
            {
                "name": p.name,
                "version": p.version,
                "state": p.state.value,
                "source": p.source,
                "detail": p.detail,
            }
            for p in plugins.statuses()
        ]

    @app.get("/api/settings")
    async def get_settings() -> dict[str, Any]:
        return {
            "profile": settings.app.profile,
            "models": {
                "chat": f"{settings.llm.roles.chat.provider}/{settings.llm.roles.chat.model}",
                "fast": f"{settings.llm.roles.fast.provider}/{settings.llm.roles.fast.model}",
                "vision": f"{settings.llm.roles.vision.provider}/{settings.llm.roles.vision.model}",
            },
            "voice": {
                "enabled": settings.voice.enabled,
                "wake_words": settings.voice.wake.words,
                "voice_id": settings.voice.tts.voice_id,
            },
            "theme": settings.ui.theme,
        }

    @app.post("/api/upload")
    async def upload(file: UploadFile) -> dict[str, Any]:
        uploads_dir.mkdir(parents=True, exist_ok=True)
        target = uploads_dir / (file.filename or "upload.bin")
        data = await file.read()
        target.write_bytes(data)
        return {"path": str(target), "size": len(data), "name": target.name}

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        hub.add(websocket)
        await websocket.send_json({"type": "ready", "profile": settings.app.profile})
        try:
            while True:
                message = await websocket.receive_json()
                await _handle_client_message(message, websocket, orchestrator, hub)
        except WebSocketDisconnect:
            pass
        except Exception:
            logger.exception("WebSocket error")
        finally:
            hub.remove(websocket)

    return app


async def _handle_client_message(
    message: dict[str, Any],
    websocket: WebSocket,
    orchestrator: Orchestrator,
    hub: ClientHub,
) -> None:
    kind = message.get("type")
    if kind == "chat":
        text = (message.get("text") or "").strip()
        if not text:
            return
        await websocket.send_json({"type": "chat.start"})
        try:
            async for delta in orchestrator.stream_turn(text):
                await websocket.send_json({"type": "chat.delta", "text": delta})
        except Exception as exc:
            logger.exception("Chat turn failed")
            await websocket.send_json({"type": "chat.error", "message": str(exc)})
        await websocket.send_json({"type": "chat.done"})
    elif kind == "confirm.response":
        hub.resolve_confirmation(message.get("id", ""), bool(message.get("approved")))
    elif kind == "ping":
        await websocket.send_json({"type": "pong"})
