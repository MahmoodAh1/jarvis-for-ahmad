"""Base event type for the internal event bus (ARCHITECTURE.md §7).

Concrete event payloads subclass ``Event`` and add typed fields. Events are
frozen: once published, nothing may mutate them.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from enum import IntEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

TOPIC_PATTERN = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")


class EventPriority(IntEnum):
    NORMAL = 0
    HIGH = 1  # barge-in, shutdown: bypasses queued backlog


class Event(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    topic: str
    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source: str = Field(min_length=1)
    correlation_id: UUID | None = None
    priority: EventPriority = EventPriority.NORMAL

    @field_validator("topic")
    @classmethod
    def _topic_shape(cls, value: str) -> str:
        if not TOPIC_PATTERN.match(value):
            raise ValueError(
                f"invalid topic {value!r}: lowercase dot-separated segments only "
                "(wildcards belong to subscriptions, not published events)"
            )
        return value
