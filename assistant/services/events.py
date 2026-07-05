"""Productivity bus events."""

from __future__ import annotations

from assistant.models.events import Event

REMINDER_FIRED = "reminder.fired"
TIMER_FIRED = "timer.fired"


class ReminderFiredEvent(Event):
    topic: str = REMINDER_FIRED
    text: str


class TimerFiredEvent(Event):
    topic: str = TIMER_FIRED
    label: str
