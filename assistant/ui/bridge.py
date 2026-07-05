"""Bus ↔ Qt bridge.

The only place the event bus and Qt meet. Subscribes to bus topics and a
Loguru sink, re-emitting them as Qt signals so widgets stay decoupled from the
bus. With qasync, bus handlers run on the Qt thread, but the Loguru sink may
fire from worker threads — Qt delivers those signals via queued connections,
so widget updates remain thread-safe.
"""

from __future__ import annotations

from typing import Any

from loguru import logger
from PySide6.QtCore import QObject, Signal

from assistant.core.events.bus import EventBus
from assistant.models.events import Event


class UiBridge(QObject):
    voice_state = Signal(str)
    error = Signal(str)
    log_line = Signal(str)
    plan_created = Signal(str)
    agent_activity = Signal(str)

    def __init__(self, bus: EventBus) -> None:
        super().__init__()
        self._bus = bus
        self._subs = [
            bus.subscribe("voice.state.changed", self._on_state, name="ui-bridge"),
            bus.subscribe("system.error", self._on_error, name="ui-bridge"),
            bus.subscribe("agent.plan.created", self._on_plan, name="ui-bridge"),
            bus.subscribe("agent.task.started", self._on_agent, name="ui-bridge"),
        ]
        self._sink_id = logger.add(
            self._on_log,
            level="INFO",
            format="{time:HH:mm:ss} | {level: <7} | {message}",
            enqueue=False,
        )

    async def _on_state(self, event: Event) -> None:
        self.voice_state.emit(getattr(event, "new_state", "idle"))

    async def _on_error(self, event: Event) -> None:
        self.error.emit(getattr(event, "error_message", "unknown error"))

    async def _on_plan(self, event: Event) -> None:
        self.plan_created.emit(f"Planning {getattr(event, 'step_count', '?')} step(s)…")

    async def _on_agent(self, event: Event) -> None:
        self.agent_activity.emit(f"{getattr(event, 'agent', '?')} working…")

    def _on_log(self, message: Any) -> None:
        self.log_line.emit(str(message).rstrip())

    def close(self) -> None:
        logger.remove(self._sink_id)
        for sub in self._subs:
            self._bus.unsubscribe(sub)
