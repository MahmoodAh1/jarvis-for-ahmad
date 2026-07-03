"""Async in-process event bus (ARCHITECTURE.md §7).

Design decisions:

- **Per-subscriber bounded queues**, each drained by its own task: a slow
  consumer can never stall another consumer. With ``Overflow.BLOCK`` a full
  queue back-pressures the *publisher* (must-not-lose consumers); with
  ``Overflow.DROP_OLDEST`` the oldest waiting event is shed (telemetry-ish
  consumers). Handlers run serially per subscription.
- **Priority lane**: HIGH events (barge-in, shutdown) go into an unbounded
  fast lane that drains before any queued NORMAL backlog.
- **Error containment**: a handler exception is caught, logged, counted, and
  republished as ``system.error`` — unless the failing event *was* a
  ``system.error`` (no loops). One bad handler cannot take down the bus.
- Delivery is at-most-once, in-process. Durability belongs to SQLite, not
  the bus.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from loguru import logger

from assistant.core.errors import BusError, RequestTimeoutError
from assistant.core.events.middleware import BusMiddleware
from assistant.core.events.system import ErrorEvent
from assistant.core.events.topics import (
    SUBSCRIPTION_PATTERN,
    SYSTEM_ERROR,
    topic_matches,
)
from assistant.models.events import Event, EventPriority
from assistant.utils.aio import spawn

Handler = Callable[[Event], Awaitable[None]]


class Overflow(StrEnum):
    BLOCK = "block"
    DROP_OLDEST = "drop_oldest"


@dataclass
class BusStats:
    published: int = 0
    delivered: int = 0
    dropped: int = 0
    handler_errors: int = 0


class _PriorityChannel:
    """Two-lane FIFO: the HIGH lane drains before the bounded NORMAL lane."""

    def __init__(self, maxsize: int, overflow: Overflow) -> None:
        self._maxsize = maxsize
        self._overflow = overflow
        self._high: deque[Event] = (
            deque()
        )  # unbounded: HIGH events are rare and critical
        self._normal: deque[Event] = deque()
        self._ready = asyncio.Event()
        self._space = asyncio.Event()
        self._space.set()

    def put_high(self, event: Event) -> None:
        self._high.append(event)
        self._ready.set()

    async def put(self, event: Event) -> bool:
        """Queue a NORMAL event. Returns True if an older event was dropped."""
        dropped = False
        if self._overflow is Overflow.DROP_OLDEST:
            if len(self._normal) >= self._maxsize:
                self._normal.popleft()
                dropped = True
        else:
            while len(self._normal) >= self._maxsize:
                self._space.clear()
                await self._space.wait()
        self._normal.append(event)
        self._ready.set()
        return dropped

    async def get(self) -> Event:
        while True:
            if self._high:
                return self._high.popleft()
            if self._normal:
                event = self._normal.popleft()
                if len(self._normal) < self._maxsize:
                    self._space.set()
                return event
            self._ready.clear()
            await self._ready.wait()


class Subscription:
    """Handle returned by ``subscribe()``; pass to ``unsubscribe()``."""

    def __init__(
        self, pattern: str, handler: Handler, name: str, channel: _PriorityChannel
    ):
        self.pattern = pattern
        self.handler = handler
        self.name = name
        self.channel = channel
        self.task: asyncio.Task[None] | None = None


class EventBus:
    def __init__(self, middleware: list[BusMiddleware] | None = None) -> None:
        self._middleware = list(middleware or [])
        self._subscriptions: list[Subscription] = []
        self._pending: dict[UUID, asyncio.Future[Event]] = {}
        self._stats = BusStats()
        self._stopped = False

    @property
    def stats(self) -> BusStats:
        return self._stats

    def subscribe(
        self,
        pattern: str,
        handler: Handler,
        *,
        name: str | None = None,
        queue_size: int = 256,
        overflow: Overflow = Overflow.BLOCK,
    ) -> Subscription:
        """Register ``handler`` for topics matching ``pattern``.

        Must be called with a running event loop (the drainer task starts
        immediately).
        """
        self._ensure_running()
        if not SUBSCRIPTION_PATTERN.match(pattern):
            raise BusError(f"invalid subscription pattern {pattern!r}")
        sub_name = name or getattr(handler, "__qualname__", "handler")
        subscription = Subscription(
            pattern, handler, sub_name, _PriorityChannel(queue_size, overflow)
        )
        subscription.task = spawn(
            self._drain(subscription), name=f"bus-drain:{sub_name}"
        )
        self._subscriptions.append(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        if subscription in self._subscriptions:
            self._subscriptions.remove(subscription)
        if subscription.task is not None:
            subscription.task.cancel()

    async def publish(self, event: Event) -> None:
        """Deliver ``event`` to every matching subscriber's queue.

        Returns once the event is enqueued everywhere; a full BLOCK queue
        back-pressures this call. Puts run concurrently, so one full queue
        does not delay enqueueing for other subscribers.
        """
        self._ensure_running()
        self._stats.published += 1

        for middleware in self._middleware:
            try:
                await middleware.on_publish(event)
            except Exception:
                logger.exception(
                    "Bus middleware {!r} failed", type(middleware).__name__
                )

        if event.correlation_id is not None:
            future = self._pending.pop(event.correlation_id, None)
            if future is not None and not future.done():
                future.set_result(event)

        puts = []
        for subscription in list(self._subscriptions):
            if not topic_matches(subscription.pattern, event.topic):
                continue
            if event.priority is EventPriority.HIGH:
                subscription.channel.put_high(event)
            else:
                puts.append(self._put(subscription, event))
        if puts:
            await asyncio.gather(*puts)

    async def request(self, event: Event, *, timeout: float = 5.0) -> Event:
        """Publish ``event`` and await a reply carrying ``correlation_id == event.id``."""
        future: asyncio.Future[Event] = asyncio.get_running_loop().create_future()
        self._pending[event.id] = future
        try:
            await self.publish(event)
            return await asyncio.wait_for(future, timeout)
        except TimeoutError:
            raise RequestTimeoutError(
                f"no reply to {event.topic!r} within {timeout}s"
            ) from None
        finally:
            self._pending.pop(event.id, None)

    async def stop(self) -> None:
        """Cancel all drainers and pending requests. Idempotent."""
        if self._stopped:
            return
        self._stopped = True
        tasks = [s.task for s in self._subscriptions if s.task is not None]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._subscriptions.clear()
        for future in self._pending.values():
            if not future.done():
                future.cancel()
        self._pending.clear()

    async def _put(self, subscription: Subscription, event: Event) -> None:
        dropped = await subscription.channel.put(event)
        if dropped:
            self._stats.dropped += 1
            logger.debug(
                "Dropped oldest queued event for subscriber {!r}", subscription.name
            )

    async def _drain(self, subscription: Subscription) -> None:
        while True:
            event = await subscription.channel.get()
            try:
                await subscription.handler(event)
                self._stats.delivered += 1
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._stats.handler_errors += 1
                logger.exception(
                    "Subscriber {!r} failed handling {!r}",
                    subscription.name,
                    event.topic,
                )
                if event.topic != SYSTEM_ERROR:
                    with suppress(BusError):  # bus may be stopping concurrently
                        await self.publish(
                            ErrorEvent(
                                source="event_bus",
                                failed_topic=event.topic,
                                subscriber=subscription.name,
                                error_type=type(exc).__name__,
                                error_message=str(exc),
                            )
                        )

    def _ensure_running(self) -> None:
        if self._stopped:
            raise BusError("event bus is stopped")
