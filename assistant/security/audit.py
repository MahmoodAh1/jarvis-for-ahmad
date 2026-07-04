"""Append-only audit log in SQLite.

Every tool authorization, confirmation decision, and execution outcome lands
here with a correlation id, so any past action is reconstructible. Parameters
are secret-scrubbed before storage.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select

from assistant.database.engine import Database
from assistant.database.orm import AuditRow, from_db, to_db
from assistant.utils.logging import scrub_secrets


@dataclass(frozen=True)
class AuditEntry:
    ts: datetime
    category: str
    action: str
    decision: str
    params: str | None
    detail: str
    correlation_id: str | None


class AuditLog:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def record(
        self,
        category: str,
        action: str,
        *,
        decision: str,
        params: dict[str, Any] | None = None,
        detail: str = "",
        correlation_id: UUID | None = None,
    ) -> None:
        params_json = scrub_secrets(json.dumps(params)) if params is not None else None
        async with self._db.session() as session, session.begin():
            session.add(
                AuditRow(
                    ts=to_db(datetime.now(UTC)),
                    category=category,
                    action=action,
                    decision=decision,
                    params=params_json,
                    detail=scrub_secrets(detail) if detail else "",
                    correlation_id=str(correlation_id) if correlation_id else None,
                )
            )

    async def recent(self, limit: int = 50) -> list[AuditEntry]:
        async with self._db.session() as session:
            result = await session.execute(
                select(AuditRow).order_by(AuditRow.id.desc()).limit(limit)
            )
            return [
                AuditEntry(
                    ts=from_db(row.ts),
                    category=row.category,
                    action=row.action,
                    decision=row.decision,
                    params=row.params,
                    detail=row.detail,
                    correlation_id=row.correlation_id,
                )
                for row in result.scalars()
            ]
