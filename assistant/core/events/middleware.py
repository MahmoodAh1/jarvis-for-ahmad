"""Bus middleware: observe-only taps that run on every publish.

The audit and metrics middleware land with the security and observability
milestones; the debug logger is the single place where all event traffic can
be watched today.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from loguru import logger

from assistant.models.events import Event


@runtime_checkable
class BusMiddleware(Protocol):
    async def on_publish(self, event: Event) -> None: ...


class DebugLoggingMiddleware:
    """Logs every published event at DEBUG level."""

    async def on_publish(self, event: Event) -> None:
        logger.debug(
            "event {} [{}] from {} corr={}",
            event.topic,
            event.priority.name,
            event.source,
            event.correlation_id,
        )
