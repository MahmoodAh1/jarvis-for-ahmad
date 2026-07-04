"""Executes tool calls with observability events around each one."""

from __future__ import annotations

from time import perf_counter
from uuid import UUID

from loguru import logger

from assistant.brain.events import ToolCompletedEvent, ToolStartedEvent
from assistant.core.events.bus import EventBus
from assistant.models.messages import ToolCall, ToolResult
from assistant.tools.registry import ToolRegistry

_PREVIEW_CHARS = 200


class ToolExecutor:
    def __init__(
        self, registry: ToolRegistry, bus: EventBus, *, timeout_s: float
    ) -> None:
        self._registry = registry
        self._bus = bus
        self._timeout_s = timeout_s

    async def run(self, call: ToolCall, correlation_id: UUID) -> ToolResult:
        await self._bus.publish(
            ToolStartedEvent(
                source="brain",
                correlation_id=correlation_id,
                tool=call.name,
                arguments=call.arguments,
            )
        )
        started = perf_counter()
        result = await self._registry.execute(call, timeout_s=self._timeout_s)
        duration_ms = int((perf_counter() - started) * 1000)
        await self._bus.publish(
            ToolCompletedEvent(
                source="brain",
                correlation_id=correlation_id,
                tool=call.name,
                is_error=result.is_error,
                duration_ms=duration_ms,
                preview=result.content[:_PREVIEW_CHARS],
            )
        )
        log = logger.warning if result.is_error else logger.info
        log(
            "Tool {} -> {} in {}ms",
            call.name,
            "error" if result.is_error else "ok",
            duration_ms,
        )
        return result
