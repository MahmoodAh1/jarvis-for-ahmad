"""Productivity: todos, notes, reminders, timers with a fake scheduler."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from assistant.core.events.bus import EventBus
from assistant.database.engine import Database
from assistant.models.events import Event
from assistant.models.messages import ToolCall
from assistant.services.productivity import ProductivityService
from assistant.tools.registry import ToolRegistry


class FakeScheduler:
    def __init__(self) -> None:
        self.jobs: dict[str, tuple[datetime, Callable[[], Awaitable[None]]]] = {}
        self.started = False

    def start(self) -> None:
        self.started = True

    def shutdown(self) -> None:
        self.started = False

    def schedule_at(self, job_id, when, func) -> None:
        self.jobs[job_id] = (when, func)

    def cancel(self, job_id: str) -> bool:
        return self.jobs.pop(job_id, None) is not None

    def job_ids(self) -> list[str]:
        return list(self.jobs)

    async def fire(self, job_id: str) -> None:
        _when, func = self.jobs.pop(job_id)
        await func()


class FakeNotifier:
    def __init__(self) -> None:
        self.shown: list[tuple[str, str]] = []

    async def __call__(self, title: str, body: str) -> str:
        self.shown.append((title, body))
        return "shown"


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    bus = EventBus()
    yield bus
    await bus.stop()


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "prod.db")
    await database.init()
    yield database
    await database.dispose()


async def _svc(
    db, bus, scheduler, notifier
) -> tuple[ProductivityService, ToolRegistry]:
    registry = ToolRegistry()
    service = ProductivityService(db, bus, registry, notifier, scheduler=scheduler)
    await service.start()
    return service, registry


async def _call(registry: ToolRegistry, name: str, **args: object) -> str:
    result = await registry.execute(
        ToolCall(id="c", name=name, arguments=args), timeout_s=5
    )
    return result.content


async def test_todo_lifecycle(db: Database, bus: EventBus) -> None:
    _svc_obj, registry = await _svc(db, bus, FakeScheduler(), FakeNotifier())
    assert "Added todo #1" in await _call(registry, "todo.add", text="buy milk")
    await _call(registry, "todo.add", text="call bank")
    listing = await _call(registry, "todo.list")
    assert "buy milk" in listing and "call bank" in listing
    assert "Completed" in await _call(registry, "todo.complete", todo_id=1)
    assert "buy milk" not in await _call(registry, "todo.list")  # done items hidden
    assert "Removed" in await _call(registry, "todo.remove", todo_id=2)
    assert "No open todos" in await _call(registry, "todo.list")


async def test_note_lifecycle(db: Database, bus: EventBus) -> None:
    _svc_obj, registry = await _svc(db, bus, FakeScheduler(), FakeNotifier())
    await _call(registry, "note.add", content="Jarvis architecture is layered")
    await _call(registry, "note.add", content="remember to test voice")
    assert "layered" in await _call(registry, "note.search", term="architecture")
    assert "voice" not in await _call(registry, "note.search", term="architecture")
    assert "No notes matching" in await _call(registry, "note.search", term="zzz")


async def test_reminder_fires_and_notifies(db: Database, bus: EventBus) -> None:
    scheduler = FakeScheduler()
    notifier = FakeNotifier()
    _svc_obj, registry = await _svc(db, bus, scheduler, notifier)

    events: list[Event] = []
    bus.subscribe("reminder.fired", lambda e: _record(events, e))

    msg = await _call(registry, "reminder.set", text="stretch", in_minutes=10)
    assert "Reminder #1" in msg
    assert "reminder-1" in scheduler.job_ids()
    assert "stretch" in await _call(registry, "reminder.list")

    await scheduler.fire("reminder-1")
    assert notifier.shown == [("Reminder", "stretch")]
    assert "No pending reminders" in await _call(
        registry, "reminder.list"
    )  # marked fired

    for _ in range(20):
        import asyncio

        await asyncio.sleep(0)
    assert any(getattr(e, "text", None) == "stretch" for e in events)


async def test_reminder_requires_a_time(db: Database, bus: EventBus) -> None:
    _svc_obj, registry = await _svc(db, bus, FakeScheduler(), FakeNotifier())
    assert "in_minutes" in await _call(registry, "reminder.set", text="no time given")


async def test_reminder_cancel(db: Database, bus: EventBus) -> None:
    scheduler = FakeScheduler()
    _svc_obj, registry = await _svc(db, bus, scheduler, FakeNotifier())
    await _call(registry, "reminder.set", text="x", in_minutes=5)
    assert "Cancelled" in await _call(registry, "reminder.cancel", reminder_id=1)
    assert scheduler.job_ids() == []
    assert "No pending reminders" in await _call(registry, "reminder.list")


async def test_pending_reminders_rescheduled_on_start(
    db: Database, bus: EventBus
) -> None:
    # First service instance creates a reminder, then "restarts".
    scheduler1 = FakeScheduler()
    _svc1, registry1 = await _svc(db, bus, scheduler1, FakeNotifier())
    await _call(registry1, "reminder.set", text="persisted", in_minutes=30)

    scheduler2 = FakeScheduler()
    service2 = ProductivityService(
        db, bus, ToolRegistry(), FakeNotifier(), scheduler=scheduler2
    )
    await service2.start()
    assert "reminder-1" in scheduler2.job_ids()  # reloaded from SQLite


async def test_timer_fires(db: Database, bus: EventBus) -> None:
    scheduler = FakeScheduler()
    notifier = FakeNotifier()
    _svc_obj, registry = await _svc(db, bus, scheduler, notifier)
    msg = await _call(registry, "timer.start", seconds=30, label="Tea")
    assert "Tea started" in msg
    assert "Tea" in await _call(registry, "timer.list")
    [timer_id] = [j for j in scheduler.job_ids() if j.startswith("timer-")]
    await scheduler.fire(timer_id)
    assert notifier.shown == [("Timer", "Tea finished")]
    assert "No active timers" in await _call(registry, "timer.list")


async def test_timer_rejects_bad_duration(db: Database, bus: EventBus) -> None:
    _svc_obj, registry = await _svc(db, bus, FakeScheduler(), FakeNotifier())
    assert "between" in await _call(registry, "timer.start", seconds=0)
    assert "between" in await _call(registry, "timer.start", seconds=999999)


def _record(events: list[Event], event: Event):
    async def _append() -> None:
        events.append(event)

    return _append()


def test_resolve_due_absolute() -> None:
    from assistant.services.productivity import _resolve_due

    due = _resolve_due(None, "2030-01-01T12:00:00")
    assert due is not None and due.year == 2030 and due.tzinfo is UTC
    assert _resolve_due(None, "not-a-date") is None
    assert _resolve_due(None, None) is None
