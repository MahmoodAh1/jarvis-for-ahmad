"""Productivity: todos, notes, reminders, and timers.

Kernel component owning the scheduler and the productivity repositories, and
registering their tools. Reminders persist in SQLite and are rescheduled on
start (so they survive restarts); timers are in-memory one-shots. When a
reminder or timer fires it shows a toast and publishes a bus event.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from loguru import logger

from assistant.automation.common import LOW, SAFE
from assistant.core.events.bus import EventBus
from assistant.database.engine import Database
from assistant.database.repositories.productivity import (
    NoteRepository,
    ReminderRepository,
    TodoRepository,
)
from assistant.models.tools import ToolSpec
from assistant.services.events import ReminderFiredEvent, TimerFiredEvent
from assistant.services.scheduler import APScheduler, Scheduler
from assistant.tools.registry import ToolRegistry

Notifier = Callable[[str, str], Awaitable[str]]

_MAX_TIMER_S = 24 * 3600


class ProductivityService:
    name = "productivity"

    def __init__(
        self,
        db: Database,
        bus: EventBus,
        registry: ToolRegistry,
        notifier: Notifier,
        scheduler: Scheduler | None = None,
    ) -> None:
        self._bus = bus
        self._notify = notifier
        self._scheduler = scheduler or APScheduler()
        self._todos = TodoRepository(db)
        self._notes = NoteRepository(db)
        self._reminders = ReminderRepository(db)
        self._timer_seq = 0
        self._timers: dict[str, str] = {}
        self._register(registry)

    async def start(self) -> None:
        self._scheduler.start()
        pending = await self._reminders.pending()
        for reminder in pending:
            self._scheduler.schedule_at(
                f"reminder-{reminder.id}",
                reminder.due_at,
                self._make_reminder_job(reminder.id, reminder.text),
            )
        logger.info("Productivity ready ({} reminder(s) rescheduled)", len(pending))

    async def stop(self) -> None:
        self._scheduler.shutdown()

    # -- reminder / timer callbacks -------------------------------------------

    def _make_reminder_job(
        self, reminder_id: int, text: str
    ) -> Callable[[], Awaitable[None]]:
        async def job() -> None:
            await self._reminders.mark_fired(reminder_id)
            await self._notify("Reminder", text)
            await self._bus.publish(
                ReminderFiredEvent(source="productivity", text=text)
            )
            logger.info("Reminder fired: {}", text)

        return job

    def _make_timer_job(
        self, timer_id: str, label: str
    ) -> Callable[[], Awaitable[None]]:
        async def job() -> None:
            self._timers.pop(timer_id, None)
            await self._notify("Timer", f"{label} finished")
            await self._bus.publish(TimerFiredEvent(source="productivity", label=label))
            logger.info("Timer fired: {}", label)

        return job

    # -- tool registration ----------------------------------------------------

    def _register(self, registry: ToolRegistry) -> None:
        self._register_todos(registry)
        self._register_notes(registry)
        self._register_reminders(registry)
        self._register_timers(registry)

    def _register_todos(self, registry: ToolRegistry) -> None:
        async def add(text: str) -> str:
            todo_id = await self._todos.add(text)
            return f"Added todo #{todo_id}: {text}"

        async def show() -> str:
            todos = await self._todos.list()
            if not todos:
                return "No open todos."
            return "\n".join(f"#{t.id} {t.text}" for t in todos)

        async def complete(todo_id: int) -> str:
            ok = await self._todos.set_done(todo_id, True)
            return f"Completed todo #{todo_id}." if ok else f"No todo #{todo_id}."

        async def remove(todo_id: int) -> str:
            ok = await self._todos.delete(todo_id)
            return f"Removed todo #{todo_id}." if ok else f"No todo #{todo_id}."

        _reg(
            registry,
            "todo.add",
            "Add a todo item.",
            add,
            LOW,
            {"text": "string"},
            ["text"],
        )
        _reg(registry, "todo.list", "List open todos.", show, SAFE, {}, [])
        _reg(
            registry,
            "todo.complete",
            "Mark a todo done by id.",
            complete,
            LOW,
            {"todo_id": "integer"},
            ["todo_id"],
        )
        _reg(
            registry,
            "todo.remove",
            "Delete a todo by id.",
            remove,
            LOW,
            {"todo_id": "integer"},
            ["todo_id"],
        )

    def _register_notes(self, registry: ToolRegistry) -> None:
        async def add(content: str) -> str:
            note_id = await self._notes.add(content)
            return f"Saved note #{note_id}."

        async def show() -> str:
            notes = await self._notes.list(20)
            if not notes:
                return "No notes yet."
            return "\n".join(f"#{n.id} {n.content}" for n in notes)

        async def find(term: str) -> str:
            notes = await self._notes.search(term)
            if not notes:
                return f"No notes matching {term!r}."
            return "\n".join(f"#{n.id} {n.content}" for n in notes)

        async def remove(note_id: int) -> str:
            ok = await self._notes.delete(note_id)
            return f"Removed note #{note_id}." if ok else f"No note #{note_id}."

        _reg(
            registry,
            "note.add",
            "Save a note.",
            add,
            LOW,
            {"content": "string"},
            ["content"],
        )
        _reg(registry, "note.list", "List recent notes.", show, SAFE, {}, [])
        _reg(
            registry,
            "note.search",
            "Search notes by text.",
            find,
            SAFE,
            {"term": "string"},
            ["term"],
        )
        _reg(
            registry,
            "note.remove",
            "Delete a note by id.",
            remove,
            LOW,
            {"note_id": "integer"},
            ["note_id"],
        )

    def _register_reminders(self, registry: ToolRegistry) -> None:
        async def set_reminder(
            text: str, in_minutes: float | None = None, at: str | None = None
        ) -> str:
            due = _resolve_due(in_minutes, at)
            if due is None:
                return "Please give either in_minutes or an ISO datetime 'at'."
            reminder_id = await self._reminders.add(text, due)
            self._scheduler.schedule_at(
                f"reminder-{reminder_id}",
                due,
                self._make_reminder_job(reminder_id, text),
            )
            return f"Reminder #{reminder_id} set for {due.astimezone().strftime('%H:%M')}: {text}"

        async def show() -> str:
            reminders = await self._reminders.pending()
            if not reminders:
                return "No pending reminders."
            return "\n".join(
                f"#{r.id} {r.due_at.astimezone().strftime('%Y-%m-%d %H:%M')} — {r.text}"
                for r in reminders
            )

        async def cancel(reminder_id: int) -> str:
            self._scheduler.cancel(f"reminder-{reminder_id}")
            ok = await self._reminders.delete(reminder_id)
            return (
                f"Cancelled reminder #{reminder_id}."
                if ok
                else f"No reminder #{reminder_id}."
            )

        _reg(
            registry,
            "reminder.set",
            "Set a reminder (in_minutes for relative, or ISO " "'at' for absolute).",
            set_reminder,
            LOW,
            {"text": "string", "in_minutes": "number", "at": "string"},
            ["text"],
        )
        _reg(registry, "reminder.list", "List pending reminders.", show, SAFE, {}, [])
        _reg(
            registry,
            "reminder.cancel",
            "Cancel a reminder by id.",
            cancel,
            LOW,
            {"reminder_id": "integer"},
            ["reminder_id"],
        )

    def _register_timers(self, registry: ToolRegistry) -> None:
        async def start_timer(seconds: float, label: str = "Timer") -> str:
            if not 0 < seconds <= _MAX_TIMER_S:
                return f"Timer must be between 1 second and {_MAX_TIMER_S} seconds."
            self._timer_seq += 1
            timer_id = f"timer-{self._timer_seq}"
            self._timers[timer_id] = label
            self._scheduler.schedule_at(
                timer_id,
                datetime.now(UTC) + timedelta(seconds=seconds),
                self._make_timer_job(timer_id, label),
            )
            return f"{label} started for {seconds:g}s ({timer_id})."

        async def show() -> str:
            if not self._timers:
                return "No active timers."
            return "\n".join(f"{tid}: {label}" for tid, label in self._timers.items())

        async def cancel(timer_id: str) -> str:
            if self._scheduler.cancel(timer_id):
                self._timers.pop(timer_id, None)
                return f"Cancelled {timer_id}."
            return f"No active timer {timer_id!r}."

        _reg(
            registry,
            "timer.start",
            "Start a countdown timer in seconds.",
            start_timer,
            LOW,
            {"seconds": "number", "label": "string"},
            ["seconds"],
        )
        _reg(registry, "timer.list", "List active timers.", show, SAFE, {}, [])
        _reg(
            registry,
            "timer.cancel",
            "Cancel a timer by id.",
            cancel,
            LOW,
            {"timer_id": "string"},
            ["timer_id"],
        )


def _resolve_due(in_minutes: float | None, at: str | None) -> datetime | None:
    if in_minutes is not None:
        return datetime.now(UTC) + timedelta(minutes=in_minutes)
    if at:
        try:
            parsed = datetime.fromisoformat(at)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _reg(
    registry, name, description, handler, tier, props, required
):
    registry.register(
        ToolSpec(
            name=name,
            description=description,
            parameters_schema={
                "type": "object",
                "properties": {k: {"type": v} for k, v in props.items()},
                "required": required,
            },
            tier=tier,
        ),
        handler,
    )
