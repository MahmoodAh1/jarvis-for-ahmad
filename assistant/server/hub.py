"""WebSocket connection hub: fan-out to connected UI clients + bus forwarding.

Subscribes to bus topics and pushes them to every connected client as JSON
frames, so the desktop UI sees voice state, tool activity, agent plans, and
log lines in real time. Also routes confirmation requests to the UI and
resolves them from the UI's reply.
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

from loguru import logger

from assistant.core.events.bus import EventBus
from assistant.models.events import Event


class ClientHub:
    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._clients: set[Any] = set()
        self._pending_confirms: dict[str, asyncio.Future[bool]] = {}
        self._subs: list[Any] = []

    def subscribe(self) -> None:
        """Attach bus subscriptions. Call from within the running event loop."""
        if self._subs:
            return
        self._subs = [
            self._bus.subscribe("voice.state.changed", self._fwd_voice, name="ws-hub"),
            self._bus.subscribe(
                "tool.execution.completed", self._fwd_tool, name="ws-hub"
            ),
            self._bus.subscribe("agent.plan.created", self._fwd_plan, name="ws-hub"),
            self._bus.subscribe("agent.task.started", self._fwd_agent, name="ws-hub"),
            self._bus.subscribe("system.error", self._fwd_error, name="ws-hub"),
        ]

    # -- client registry ------------------------------------------------------

    def add(self, websocket: Any) -> None:
        self._clients.add(websocket)

    def remove(self, websocket: Any) -> None:
        self._clients.discard(websocket)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead: list[Any] = []
        for client in list(self._clients):
            try:
                await client.send_json(message)
            except Exception:
                dead.append(client)
        for client in dead:
            self._clients.discard(client)

    # -- confirmations over the socket ----------------------------------------

    async def request_confirmation(self, description: str) -> bool:
        if not self._clients:
            logger.warning("Confirmation needed but no UI connected — denying")
            return False
        request_id = uuid4().hex
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pending_confirms[request_id] = future
        await self.broadcast(
            {"type": "confirm.request", "id": request_id, "description": description}
        )
        try:
            return await future
        finally:
            self._pending_confirms.pop(request_id, None)

    def resolve_confirmation(self, request_id: str, approved: bool) -> None:
        future = self._pending_confirms.get(request_id)
        if future is not None and not future.done():
            future.set_result(approved)

    # -- bus -> client forwarding --------------------------------------------

    async def _fwd_voice(self, event: Event) -> None:
        await self.broadcast(
            {"type": "voice.state", "state": getattr(event, "new_state", "idle")}
        )

    async def _fwd_tool(self, event: Event) -> None:
        await self.broadcast(
            {
                "type": "tool",
                "tool": getattr(event, "tool", "?"),
                "is_error": getattr(event, "is_error", False),
                "preview": getattr(event, "preview", ""),
            }
        )

    async def _fwd_plan(self, event: Event) -> None:
        await self.broadcast(
            {"type": "agent.plan", "steps": getattr(event, "step_count", 0)}
        )

    async def _fwd_agent(self, event: Event) -> None:
        await self.broadcast(
            {"type": "agent.activity", "agent": getattr(event, "agent", "?")}
        )

    async def _fwd_error(self, event: Event) -> None:
        await self.broadcast(
            {"type": "error", "message": getattr(event, "error_message", "error")}
        )

    def close(self) -> None:
        for sub in self._subs:
            self._bus.unsubscribe(sub)
        for future in self._pending_confirms.values():
            if not future.done():
                future.set_result(False)
        self._pending_confirms.clear()
