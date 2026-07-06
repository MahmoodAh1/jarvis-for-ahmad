"""ApiServer — runs the FastAPI app under uvicorn as a kernel component.

Serves the desktop UI's backend on the shared event loop; registers a
confirmation prompt that routes to connected clients over the WebSocket.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

import uvicorn
from loguru import logger

from assistant.core.events.bus import EventBus
from assistant.server.app import create_app
from assistant.server.hub import ClientHub

if TYPE_CHECKING:
    from assistant.brain.orchestrator import Orchestrator
    from assistant.config.settings import AppSettings
    from assistant.llm.usage import UsageTracker
    from assistant.memory.manager import MemoryManager
    from assistant.plugins.manager import PluginManager
    from assistant.security.confirmations import ConfirmationService
    from assistant.tools.registry import ToolRegistry


class ApiServer:
    name = "api-server"
    stop_grace_s = 6.0

    def __init__(
        self,
        settings: AppSettings,
        bus: EventBus,
        orchestrator: Orchestrator,
        usage: UsageTracker,
        tools: ToolRegistry,
        *,
        memory: MemoryManager | None,
        plugins: PluginManager | None,
        confirmations: ConfirmationService | None,
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        self._settings = settings
        self._host = host
        self._port = port
        self._hub = ClientHub(bus)
        if confirmations is not None:
            confirmations.register_prompt(self._hub.request_confirmation)
        app = create_app(
            settings=settings,
            orchestrator=orchestrator,
            hub=self._hub,
            usage=usage,
            tools=tools,
            memory=memory,
            plugins=plugins,
            uploads_dir=settings.paths.data_dir / "uploads",
        )
        config = uvicorn.Config(
            app, host=host, port=port, log_level="warning", access_log=False
        )
        self._server = uvicorn.Server(config)
        self._task: asyncio.Task[None] | None = None

    @property
    def url(self) -> str:
        return f"http://{self._host}:{self._port}"

    async def start(self) -> None:
        self._hub.subscribe()
        # uvicorn.Server.serve() runs on the current (kernel) event loop.
        self._task = asyncio.create_task(self._server.serve(), name="api-server")
        # Wait briefly for uvicorn to bind so a client can connect immediately.
        for _ in range(100):
            if self._server.started:
                break
            await asyncio.sleep(0.05)
        logger.success("API server listening on {}  (WebSocket at /ws)", self.url)

    async def stop(self) -> None:
        self._hub.close()
        self._server.should_exit = True
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5)
            except (TimeoutError, asyncio.CancelledError):
                self._task.cancel()


def find_free_port(host: str, preferred: int) -> int:
    import socket

    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return sock.getsockname()[1]
            except OSError:
                continue
    return preferred


def default_uploads_dir(data_dir: Path) -> Path:
    return data_dir / "uploads"
