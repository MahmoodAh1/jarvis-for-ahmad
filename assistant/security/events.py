"""Security-owned bus events."""

from __future__ import annotations

from assistant.models.events import Event

CONFIRMATION_REQUIRED = "security.confirmation.required"
CONFIRMATION_RESOLVED = "security.confirmation.resolved"


class ConfirmationRequiredEvent(Event):
    topic: str = CONFIRMATION_REQUIRED
    description: str


class ConfirmationResolvedEvent(Event):
    topic: str = CONFIRMATION_RESOLVED
    description: str
    approved: bool
