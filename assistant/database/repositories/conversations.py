"""Conversation history persistence (memory tier T1)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select

from assistant.database.engine import Database
from assistant.database.orm import ConversationRow, MessageRow, to_db
from assistant.models.messages import ChatMessage


class ConversationRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(self, profile: str) -> str:
        conversation_id = str(uuid4())
        async with self._db.session() as session, session.begin():
            session.add(
                ConversationRow(
                    id=conversation_id,
                    profile=profile,
                    started_at=to_db(datetime.now(UTC)),
                )
            )
        return conversation_id

    async def add_messages(
        self, conversation_id: str, messages: list[ChatMessage]
    ) -> None:
        if not messages:
            return
        now = to_db(datetime.now(UTC))
        async with self._db.session() as session, session.begin():
            for message in messages:
                session.add(
                    MessageRow(
                        conversation_id=conversation_id,
                        role=message.role.value,
                        content=message.content,
                        tool_calls=(
                            json.dumps([tc.model_dump() for tc in message.tool_calls])
                            if message.tool_calls
                            else None
                        ),
                        tool_call_id=message.tool_call_id,
                        created_at=now,
                    )
                )

    async def message_count(self, conversation_id: str) -> int:
        async with self._db.session() as session:
            result = await session.execute(
                select(func.count(MessageRow.id)).where(
                    MessageRow.conversation_id == conversation_id
                )
            )
            return int(result.scalar_one())
