"""Memory-domain models (ARCHITECTURE.md §8)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class MemoryType(StrEnum):
    EPISODIC = "episodic"  # things that happened
    SEMANTIC = "semantic"  # facts, people, projects, goals
    PROCEDURAL = "procedural"  # learned preferences about how to act
    PROFILE = "profile"  # structured user profile; never decays


class MemoryStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"  # decayed below threshold; restorable, never silently deleted


def _utcnow() -> datetime:
    return datetime.now(UTC)


class MemoryRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    type: MemoryType
    content: str = Field(min_length=1)
    importance: int = Field(ge=1, le=10)
    entities: list[str] = Field(default_factory=list)
    status: MemoryStatus = MemoryStatus.ACTIVE
    embedding_id: str | None = None  # id of the vector in ChromaDB, once indexed
    created_at: datetime = Field(default_factory=_utcnow)
    last_accessed_at: datetime = Field(default_factory=_utcnow)
    access_count: int = Field(default=0, ge=0)
