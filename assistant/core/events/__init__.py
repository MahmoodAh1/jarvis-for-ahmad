"""Event system: bus, topics, middleware, and kernel-owned system events."""

from assistant.core.events.bus import BusStats, EventBus, Overflow, Subscription
from assistant.core.events.middleware import BusMiddleware, DebugLoggingMiddleware
from assistant.core.events.system import ErrorEvent, ReadyEvent, ShutdownEvent
from assistant.core.events.topics import (
    SYSTEM_ERROR,
    SYSTEM_READY,
    SYSTEM_SHUTDOWN,
    topic_matches,
)

__all__ = [
    "SYSTEM_ERROR",
    "SYSTEM_READY",
    "SYSTEM_SHUTDOWN",
    "BusMiddleware",
    "BusStats",
    "DebugLoggingMiddleware",
    "ErrorEvent",
    "EventBus",
    "Overflow",
    "ReadyEvent",
    "ShutdownEvent",
    "Subscription",
    "topic_matches",
]
