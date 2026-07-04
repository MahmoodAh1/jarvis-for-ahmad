"""Async SQLite engine with WAL mode and boot-time Alembic migrations.

Migrations run through a plain synchronous sqlite driver in a worker thread
(migrations don't benefit from async); the runtime engine is aiosqlite.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config as AlembicConfig
from loguru import logger
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from assistant.core.errors import DatabaseError

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _run_migrations(db_path: Path) -> None:
    config = AlembicConfig()
    config.set_main_option("script_location", str(_MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(config, "head")


class Database:
    def __init__(self, db_path: Path) -> None:
        self._path = db_path
        self._engine: AsyncEngine | None = None
        self._sessions: async_sessionmaker[AsyncSession] | None = None

    async def init(self) -> None:
        if self._engine is not None:  # shared by several components; init once
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            await asyncio.to_thread(_run_migrations, self._path)
        except Exception as exc:
            raise DatabaseError(f"migration failed for {self._path}: {exc}") from exc

        engine = create_async_engine(f"sqlite+aiosqlite:///{self._path.as_posix()}")

        @event.listens_for(engine.sync_engine, "connect")
        def _set_pragmas(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

        self._engine = engine
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)
        logger.debug("Database ready at {}", self._path)

    def session(self) -> AsyncSession:
        if self._sessions is None:
            raise DatabaseError("Database.init() has not been called")
        return self._sessions()

    async def dispose(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._sessions = None
