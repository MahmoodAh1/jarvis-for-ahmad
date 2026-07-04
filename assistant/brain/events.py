"""Brain- and tool-owned bus events."""

from __future__ import annotations

from typing import Any

from assistant.models.events import Event

TURN_STARTED = "brain.turn.started"
RESPONSE_CHUNK = "brain.response.chunk"
RESPONSE_COMPLETED = "brain.response.completed"
TOOL_STARTED = "tool.execution.started"
TOOL_COMPLETED = "tool.execution.completed"


class TurnStartedEvent(Event):
    topic: str = TURN_STARTED
    text: str


class ResponseChunkEvent(Event):
    topic: str = RESPONSE_CHUNK
    delta: str


class ResponseCompletedEvent(Event):
    topic: str = RESPONSE_COMPLETED
    text: str


class ToolStartedEvent(Event):
    topic: str = TOOL_STARTED
    tool: str
    arguments: dict[str, Any]


class ToolCompletedEvent(Event):
    topic: str = TOOL_COMPLETED
    tool: str
    is_error: bool
    duration_ms: int
    preview: str
