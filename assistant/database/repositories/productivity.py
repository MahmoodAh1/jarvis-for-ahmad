"""Repositories for todos, notes, and reminders."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, update

from assistant.database.engine import Database
from assistant.database.orm import NoteRow, ReminderRow, TodoRow, from_db, to_db


@dataclass(frozen=True)
class Todo:
    id: int
    text: str
    done: bool


@dataclass(frozen=True)
class Note:
    id: int
    content: str
    created_at: datetime


@dataclass(frozen=True)
class Reminder:
    id: int
    text: str
    due_at: datetime


class TodoRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(self, text: str) -> int:
        async with self._db.session() as session, session.begin():
            row = TodoRow(text=text, done=False, created_at=to_db(datetime.now(UTC)))
            session.add(row)
            await session.flush()
            return row.id

    async def list(self, include_done: bool = False) -> list[Todo]:
        query = select(TodoRow).order_by(TodoRow.id)
        if not include_done:
            query = query.where(TodoRow.done == False)  # noqa: E712 (SQL, not Python)
        async with self._db.session() as session:
            result = await session.execute(query)
            return [Todo(r.id, r.text, r.done) for r in result.scalars()]

    async def set_done(self, todo_id: int, done: bool = True) -> bool:
        async with self._db.session() as session, session.begin():
            result = await session.execute(
                update(TodoRow).where(TodoRow.id == todo_id).values(done=done)
            )
            return result.rowcount > 0

    async def delete(self, todo_id: int) -> bool:
        async with self._db.session() as session, session.begin():
            row = await session.get(TodoRow, todo_id)
            if row is None:
                return False
            await session.delete(row)
            return True


class NoteRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(self, content: str) -> int:
        async with self._db.session() as session, session.begin():
            row = NoteRow(content=content, created_at=to_db(datetime.now(UTC)))
            session.add(row)
            await session.flush()
            return row.id

    async def list(self, limit: int = 50) -> list[Note]:
        async with self._db.session() as session:
            result = await session.execute(
                select(NoteRow).order_by(NoteRow.id.desc()).limit(limit)
            )
            return [
                Note(r.id, r.content, from_db(r.created_at)) for r in result.scalars()
            ]

    async def search(self, term: str) -> list[Note]:
        async with self._db.session() as session:
            result = await session.execute(
                select(NoteRow)
                .where(NoteRow.content.ilike(f"%{term}%"))
                .order_by(NoteRow.id.desc())
            )
            return [
                Note(r.id, r.content, from_db(r.created_at)) for r in result.scalars()
            ]

    async def delete(self, note_id: int) -> bool:
        async with self._db.session() as session, session.begin():
            row = await session.get(NoteRow, note_id)
            if row is None:
                return False
            await session.delete(row)
            return True


class ReminderRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(self, text: str, due_at: datetime) -> int:
        async with self._db.session() as session, session.begin():
            row = ReminderRow(text=text, due_at=to_db(due_at), fired=False)
            session.add(row)
            await session.flush()
            return row.id

    async def pending(self) -> list[Reminder]:
        async with self._db.session() as session:
            result = await session.execute(
                select(ReminderRow)
                .where(ReminderRow.fired == False)  # noqa: E712
                .order_by(ReminderRow.due_at)
            )
            return [Reminder(r.id, r.text, from_db(r.due_at)) for r in result.scalars()]

    async def mark_fired(self, reminder_id: int) -> None:
        async with self._db.session() as session, session.begin():
            await session.execute(
                update(ReminderRow)
                .where(ReminderRow.id == reminder_id)
                .values(fired=True)
            )

    async def delete(self, reminder_id: int) -> bool:
        async with self._db.session() as session, session.begin():
            row = await session.get(ReminderRow, reminder_id)
            if row is None:
                return False
            await session.delete(row)
            return True
