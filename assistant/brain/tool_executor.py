"""Executes tool calls: security gate first, then execution, with
observability events and audit records around each step."""

from __future__ import annotations

from time import perf_counter
from typing import TYPE_CHECKING
from uuid import UUID

from loguru import logger

from assistant.brain.events import ToolCompletedEvent, ToolStartedEvent
from assistant.core.events.bus import EventBus
from assistant.models.messages import ToolCall, ToolResult
from assistant.tools.registry import ToolRegistry

if TYPE_CHECKING:
    from assistant.security.service import SecurityService

_PREVIEW_CHARS = 200


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        bus: EventBus,
        *,
        timeout_s: float,
        security: SecurityService | None = None,
    ) -> None:
        self._registry = registry
        self._bus = bus
        self._timeout_s = timeout_s
        self._security = security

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

        result: ToolResult | None = None
        spec = self._registry.spec(call.name)
        if self._security is not None and spec is not None:
            verdict = await self._security.authorize_tool(spec, call, correlation_id)
            if not verdict.allowed:
                result = ToolResult(
                    tool_call_id=call.id,
                    content=f"Not executed — {verdict.reason}.",
                    is_error=True,
                )
        if result is None:
            result = await self._registry.execute(call, timeout_s=self._timeout_s)
            if self._security is not None:
                await self._security.audit_tool_result(call, result, correlation_id)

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
