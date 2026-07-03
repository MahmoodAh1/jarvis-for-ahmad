"""Kernel-owned system events."""

from __future__ import annotations

from assistant.core.events.topics import SYSTEM_ERROR, SYSTEM_READY, SYSTEM_SHUTDOWN
from assistant.models.events import Event, EventPriority


class ReadyEvent(Event):
    """All components started; the assistant is operational."""

    topic: str = SYSTEM_READY


class ShutdownEvent(Event):
    """Request a graceful shutdown. HIGH priority: bypasses queued backlog."""

    topic: str = SYSTEM_SHUTDOWN
    priority: EventPriority = EventPriority.HIGH
    reason: str = "requested"


class ErrorEvent(Event):
    """A subscriber's handler raised; published by the bus for observability."""

    topic: str = SYSTEM_ERROR
    failed_topic: str
    subscriber: str
    error_type: str
    error_message: str
