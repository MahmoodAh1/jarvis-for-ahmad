"""Database: migrations, repositories, timezone round-tripping."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from assistant.database.engine import Database
from assistant.database.repositories.conversations import ConversationRepository
from assistant.database.repositories.memories import MemoryRepository
from assistant.models.memory import MemoryRecord, MemoryStatus, MemoryType
from assistant.models.messages import ChatMessage, Role, ToolCall


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "test.db")
    await database.init()
    yield database
    await database.dispose()


def _record(**overrides: object) -> MemoryRecord:
    defaults: dict[str, object] = {
        "type": MemoryType.SEMANTIC,
        "content": "user runs an AI services company",
        "importance": 8,
        "entities": ["company"],
    }
    defaults.update(overrides)
    return MemoryRecord(**defaults)  # type: ignore[arg-type]


async def test_migrations_create_schema_and_are_idempotent(tmp_path: Path) -> None:
    database = Database(tmp_path / "fresh.db")
    await database.init()
    await database.dispose()
    await database.init()  # re-running migrations must be a no-op
    repo = MemoryRepository(database)
    assert await repo.active() == []
    await database.dispose()


async def test_memory_roundtrip_preserves_fields(db: Database) -> None:
    repo = MemoryRepository(db)
    record = _record()
    await repo.add(record)
    loaded = await repo.get(str(record.id))
    assert loaded is not None
    assert loaded.content == record.content
    assert loaded.importance == 8
    assert loaded.entities == ["company"]
    assert loaded.type is MemoryType.SEMANTIC
    assert loaded.created_at.tzinfo is UTC  # timezone survives the round trip


async def test_bump_access(db: Database) -> None:
    repo = MemoryRepository(db)
    record = _record()
    await repo.add(record)
    later = datetime.now(UTC) + timedelta(hours=1)
    await repo.bump_access([str(record.id)], later)
    loaded = await repo.get(str(record.id))
    assert loaded is not None
    assert loaded.access_count == 1
    assert loaded.last_accessed_at > record.last_accessed_at


async def test_set_status_filters_active(db: Database) -> None:
    repo = MemoryRepository(db)
    keep, archive = _record(), _record(content="stale detail", importance=1)
    await repo.add(keep)
    await repo.add(archive)
    await repo.set_status([str(archive.id)], MemoryStatus.ARCHIVED)
    active = await repo.active()
    assert [r.id for r in active] == [keep.id]


async def test_conversation_persistence(db: Database) -> None:
    repo = ConversationRepository(db)
    conversation_id = await repo.create(profile="default")
    await repo.add_messages(
        conversation_id,
        [
            ChatMessage(role=Role.USER, content="hi"),
            ChatMessage(
                role=Role.ASSISTANT,
                tool_calls=[ToolCall(id="t1", name="system.time")],
            ),
            ChatMessage(role=Role.TOOL, content="noon", tool_call_id="t1"),
            ChatMessage(role=Role.ASSISTANT, content="It is noon."),
        ],
    )
    assert await repo.message_count(conversation_id) == 4
