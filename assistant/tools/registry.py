"""Tool registry: name -> (spec, async handler).

``execute`` never raises for content-level problems (unknown tool, bad
arguments, handler failure, timeout) — it returns an error ``ToolResult``
so the model can see what went wrong and recover in-conversation. Only
programmer errors (registering a non-async handler, duplicate names) raise.
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from loguru import logger

from assistant.core.errors import ToolError
from assistant.models.messages import ToolCall, ToolResult
from assistant.models.tools import ToolSpec

ToolHandler = Callable[..., Awaitable[str]]


@dataclass(frozen=True)
class Tool:
    spec: ToolSpec
    handler: ToolHandler


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, spec: ToolSpec, handler: ToolHandler) -> None:
        if spec.name in self._tools:
            raise ToolError(f"tool {spec.name!r} is already registered")
        if not inspect.iscoroutinefunction(handler):
            raise ToolError(f"tool {spec.name!r} handler must be an async function")
        self._tools[spec.name] = Tool(spec=spec, handler=handler)
        logger.debug("Registered tool {!r} (tier {})", spec.name, spec.tier.name)

    def unregister(self, name: str) -> None:
        """Remove a tool (used when a plugin stops)."""
        self._tools.pop(name, None)

    def specs(self) -> list[ToolSpec]:
        return [tool.spec for tool in self._tools.values()]

    def spec(self, name: str) -> ToolSpec | None:
        tool = self._tools.get(name)
        return tool.spec if tool else None

    def names(self) -> list[str]:
        return sorted(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    async def execute(self, call: ToolCall, *, timeout_s: float) -> ToolResult:
        tool = self._tools.get(call.name)
        if tool is None:
            known = ", ".join(self.names()) or "none"
            return ToolResult(
                tool_call_id=call.id,
                content=f"Unknown tool {call.name!r}. Available tools: {known}",
                is_error=True,
            )
        try:
            coroutine = tool.handler(**call.arguments)
        except TypeError as exc:
            return ToolResult(
                tool_call_id=call.id,
                content=f"Invalid arguments for {call.name}: {exc}",
                is_error=True,
            )
        try:
            content: Any = await asyncio.wait_for(coroutine, timeout_s)
        except TimeoutError:
            return ToolResult(
                tool_call_id=call.id,
                content=f"{call.name} timed out after {timeout_s:g}s",
                is_error=True,
            )
        except Exception as exc:
            logger.exception("Tool {!r} raised", call.name)
            return ToolResult(
                tool_call_id=call.id,
                content=f"{call.name} failed: {type(exc).__name__}: {exc}",
                is_error=True,
            )
        return ToolResult(tool_call_id=call.id, content=str(content))
