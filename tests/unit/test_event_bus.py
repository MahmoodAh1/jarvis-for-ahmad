"""Event bus: matching, isolation, priority, overflow, containment, request/response."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from assistant.core.errors import BusError, RequestTimeoutError
from assistant.core.events.bus import EventBus, Overflow
from assistant.core.events.topics import SYSTEM_ERROR, topic_matches
from assistant.models.events import Event, EventPriority


class NumberedEvent(Event):
    n: int = 0


def _event(topic: str = "test.topic", **kwargs: object) -> NumberedEvent:
    return NumberedEvent(topic=topic, source="tests", **kwargs)  # type: ignore[arg-type]


async def _settle(turns: int = 20) -> None:
    """Let queued drainer tasks run to completion (no real timers involved)."""
    for _ in range(turns):
        await asyncio.sleep(0)


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    bus = EventBus()
    yield bus
    await bus.stop()


@pytest.mark.parametrize(
    ("pattern", "topic", "expected"),
    [
        ("*", "anything.at.all", True),
        ("voice.wake", "voice.wake", True),
        ("voice.wake", "voice.wakeword", False),
        ("voice.*", "voice.transcript.final", True),
        ("voice.*", "voice.wake", True),
        ("voice.*", "voice", False),
        ("voice.*.final", "voice.transcript.final", True),
        ("voice.*.final", "voice.transcript.partial", False),
        ("voice.wake", "brain.wake", False),
    ],
)
def test_topic_matches(pattern: str, topic: str, expected: bool) -> None:
    assert topic_matches(pattern, topic) is expected


async def test_exact_topic_delivery(bus: EventBus) -> None:
    received: list[Event] = []

    async def handler(event: Event) -> None:
        received.append(event)

    bus.subscribe("test.topic", handler)
    await bus.publish(_event("test.topic"))
    await bus.publish(_event("other.topic"))
    await _settle()
    assert [e.topic for e in received] == ["test.topic"]


async def test_wildcard_subscription(bus: EventBus) -> None:
    received: list[str] = []

    async def handler(event: Event) -> None:
        received.append(event.topic)

    bus.subscribe("voice.*", handler)
    await bus.publish(_event("voice.wake"))
    await bus.publish(_event("voice.transcript.final"))
    await bus.publish(_event("brain.response"))
    await _settle()
    assert received == ["voice.wake", "voice.transcript.final"]


async def test_fifo_order_per_subscription(bus: EventBus) -> None:
    received: list[int] = []

    async def handler(event: Event) -> None:
        received.append(event.n)  # type: ignore[attr-defined]

    bus.subscribe("test.topic", handler)
    for n in range(5):
        await bus.publish(_event(n=n))
    await _settle()
    assert received == [0, 1, 2, 3, 4]


async def test_slow_subscriber_does_not_block_fast_one(bus: EventBus) -> None:
    gate = asyncio.Event()
    slow: list[int] = []
    fast: list[int] = []

    async def slow_handler(event: Event) -> None:
        await gate.wait()
        slow.append(event.n)  # type: ignore[attr-defined]

    async def fast_handler(event: Event) -> None:
        fast.append(event.n)  # type: ignore[attr-defined]

    bus.subscribe("test.topic", slow_handler)
    bus.subscribe("test.topic", fast_handler)
    await bus.publish(_event(n=1))
    await bus.publish(_event(n=2))
    await _settle()
    assert fast == [1, 2]
    assert slow == []
    gate.set()
    await _settle()
    assert slow == [1, 2]


async def test_high_priority_jumps_queue(bus: EventBus) -> None:
    gate = asyncio.Event()
    order: list[int] = []

    async def handler(event: Event) -> None:
        order.append(event.n)  # type: ignore[attr-defined]
        await gate.wait()

    bus.subscribe("test.topic", handler)
    await bus.publish(_event(n=1))
    await _settle()  # n=1 is now in-flight, holding the gate
    await bus.publish(_event(n=2))
    await bus.publish(_event(n=3, priority=EventPriority.HIGH))
    gate.set()
    await _settle()
    assert order == [1, 3, 2]


async def test_drop_oldest_overflow(bus: EventBus) -> None:
    gate = asyncio.Event()
    received: list[int] = []

    async def handler(event: Event) -> None:
        received.append(event.n)  # type: ignore[attr-defined]
        await gate.wait()

    bus.subscribe("test.topic", handler, queue_size=2, overflow=Overflow.DROP_OLDEST)
    await bus.publish(_event(n=1))
    await _settle()  # n=1 in-flight; queue empty
    await bus.publish(_event(n=2))
    await bus.publish(_event(n=3))
    await bus.publish(_event(n=4))  # queue full -> drops n=2
    gate.set()
    await _settle()
    assert received == [1, 3, 4]
    assert bus.stats.dropped == 1


async def test_block_overflow_backpressures_publisher(bus: EventBus) -> None:
    gate = asyncio.Event()

    async def handler(event: Event) -> None:
        await gate.wait()

    bus.subscribe("test.topic", handler, queue_size=1, overflow=Overflow.BLOCK)
    await bus.publish(_event(n=1))
    await _settle()  # n=1 in-flight
    await bus.publish(_event(n=2))  # fills the queue
    blocked = asyncio.ensure_future(bus.publish(_event(n=3)))
    await _settle()
    assert not blocked.done()
    gate.set()
    await asyncio.wait_for(blocked, timeout=1.0)


async def test_handler_error_is_contained(bus: EventBus) -> None:
    received: list[str] = []
    errors: list[Event] = []

    async def bad_handler(event: Event) -> None:
        raise RuntimeError("boom")

    async def good_handler(event: Event) -> None:
        received.append(event.topic)

    async def error_listener(event: Event) -> None:
        errors.append(event)

    bus.subscribe("test.topic", bad_handler, name="bad")
    bus.subscribe("test.topic", good_handler)
    bus.subscribe(SYSTEM_ERROR, error_listener)
    await bus.publish(_event("test.topic"))
    await _settle()

    assert received == ["test.topic"]
    assert bus.stats.handler_errors == 1
    assert len(errors) == 1
    assert getattr(errors[0], "failed_topic", None) == "test.topic"
    assert getattr(errors[0], "subscriber", None) == "bad"


async def test_error_in_error_handler_does_not_loop(bus: EventBus) -> None:
    calls: list[str] = []

    async def bad_error_handler(event: Event) -> None:
        calls.append(event.topic)
        raise RuntimeError("boom in error handler")

    bus.subscribe(SYSTEM_ERROR, bad_error_handler)
    await bus.publish(_event(SYSTEM_ERROR))
    await _settle()
    assert calls == [SYSTEM_ERROR]  # handled once, never republished
    assert bus.stats.handler_errors == 1


async def test_request_response(bus: EventBus) -> None:
    async def responder(event: Event) -> None:
        await bus.publish(
            Event(topic="test.reply", source="responder", correlation_id=event.id)
        )

    bus.subscribe("test.request", responder)
    reply = await bus.request(_event("test.request"), timeout=1.0)
    assert reply.topic == "test.reply"


async def test_request_timeout(bus: EventBus) -> None:
    with pytest.raises(RequestTimeoutError):
        await bus.request(_event("test.request"), timeout=0.05)


async def test_unsubscribe_stops_delivery(bus: EventBus) -> None:
    received: list[Event] = []

    async def handler(event: Event) -> None:
        received.append(event)

    subscription = bus.subscribe("test.topic", handler)
    await bus.publish(_event())
    await _settle()
    bus.unsubscribe(subscription)
    await bus.publish(_event())
    await _settle()
    assert len(received) == 1


async def test_stopped_bus_rejects_use(bus: EventBus) -> None:
    async def handler(event: Event) -> None:
        pass

    await bus.stop()
    with pytest.raises(BusError):
        await bus.publish(_event())
    with pytest.raises(BusError):
        bus.subscribe("test.topic", handler)


async def test_invalid_subscription_pattern_rejected(bus: EventBus) -> None:
    async def handler(event: Event) -> None:
        pass

    with pytest.raises(BusError):
        bus.subscribe("Voice.Wake", handler)
    with pytest.raises(BusError):
        bus.subscribe("voice..wake", handler)
