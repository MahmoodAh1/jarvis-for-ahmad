"""Memory persistence (SQLite is the source of truth; ChromaDB is the index)."""

from __future__ import annotations

import json
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update

from assistant.database.engine import Database
from assistant.database.orm import MemoryRow, from_db, to_db
from assistant.models.memory import MemoryRecord, MemoryStatus, MemoryType


def _to_record(row: MemoryRow) -> MemoryRecord:
    return MemoryRecord(
        id=UUID(row.id),
        type=MemoryType(row.type),
        content=row.content,
        importance=row.importance,
        entities=json.loads(row.entities),
        status=MemoryStatus(row.status),
        created_at=from_db(row.created_at),
        last_accessed_at=from_db(row.last_accessed_at),
        access_count=row.access_count,
    )


class MemoryRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(self, record: MemoryRecord) -> None:
        async with self._db.session() as session, session.begin():
            session.add(
                MemoryRow(
                    id=str(record.id),
                    type=record.type.value,
                    content=record.content,
                    importance=record.importance,
                    entities=json.dumps(record.entities),
                    status=record.status.value,
                    created_at=to_db(record.created_at),
                    last_accessed_at=to_db(record.last_accessed_at),
                    access_count=record.access_count,
                )
            )

    async def get(self, memory_id: str) -> MemoryRecord | None:
        async with self._db.session() as session:
            row = await session.get(MemoryRow, memory_id)
            return _to_record(row) if row else None

    async def get_many(self, memory_ids: list[str]) -> list[MemoryRecord]:
        if not memory_ids:
            return []
        async with self._db.session() as session:
            result = await session.execute(
                select(MemoryRow).where(MemoryRow.id.in_(memory_ids))
            )
            return [_to_record(row) for row in result.scalars()]

    async def active(self, type_: MemoryType | None = None) -> list[MemoryRecord]:
        query = select(MemoryRow).where(MemoryRow.status == MemoryStatus.ACTIVE.value)
        if type_ is not None:
            query = query.where(MemoryRow.type == type_.value)
        async with self._db.session() as session:
            result = await session.execute(query)
            return [_to_record(row) for row in result.scalars()]

    async def recent(self, limit: int) -> list[MemoryRecord]:
        query = (
            select(MemoryRow)
            .where(MemoryRow.status == MemoryStatus.ACTIVE.value)
            .order_by(MemoryRow.last_accessed_at.desc())
            .limit(limit)
        )
        async with self._db.session() as session:
            result = await session.execute(query)
            return [_to_record(row) for row in result.scalars()]

    async def bump_access(self, memory_ids: list[str], now: datetime) -> None:
        if not memory_ids:
            return
        async with self._db.session() as session, session.begin():
            await session.execute(
                update(MemoryRow)
                .where(MemoryRow.id.in_(memory_ids))
                .values(
                    last_accessed_at=to_db(now),
                    access_count=MemoryRow.access_count + 1,
                )
            )

    async def merge_bump(self, memory_id: str, importance: int, now: datetime) -> None:
        """Reinforce an existing memory instead of inserting a duplicate."""
        async with self._db.session() as session, session.begin():
            await session.execute(
                update(MemoryRow)
                .where(MemoryRow.id == memory_id)
                .values(
                    importance=importance,
                    last_accessed_at=to_db(now),
                    access_count=MemoryRow.access_count + 1,
                )
            )

    async def set_status(self, memory_ids: list[str], status: MemoryStatus) -> None:
        if not memory_ids:
            return
        async with self._db.session() as session, session.begin():
            await session.execute(
                update(MemoryRow)
                .where(MemoryRow.id.in_(memory_ids))
                .values(status=status.value)
            )
