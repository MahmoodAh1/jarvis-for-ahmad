"""Extracts memory candidates from a completed exchange (fast model, post-turn).

Runs in the background after each reply; failures are logged and swallowed —
memory extraction must never break or slow a conversation.
"""

from __future__ import annotations

from loguru import logger
from pydantic import BaseModel, Field

from assistant.core.errors import LLMError
from assistant.llm.router import ModelRouter
from assistant.llm.structured import generate_structured
from assistant.models.memory import MemoryType
from assistant.models.messages import ChatMessage, Role

_INSTRUCTIONS = """\
You maintain long-term memory for a personal AI assistant. Given one exchange
between the user and the assistant, extract facts worth remembering across
future sessions:

- user preferences (tools, styles, likes/dislikes)
- durable personal/professional facts
- ongoing projects and goals
- corrections about how the assistant should behave (type: procedural)

Rules: only durable facts, stated or clearly implied. Ignore small talk,
one-off requests, and anything true only right now. Write each memory as one
self-contained sentence about "the user". If nothing is worth remembering,
return an empty list. Importance: 1 = trivia, 10 = identity-defining."""


class CandidateMemory(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    type: MemoryType
    importance: int = Field(ge=1, le=10)
    entities: list[str] = Field(default_factory=list)


class ExtractedMemories(BaseModel):
    memories: list[CandidateMemory] = Field(default_factory=list)


class MemoryExtractor:
    def __init__(self, router: ModelRouter, *, max_per_exchange: int) -> None:
        self._router = router
        self._max = max_per_exchange

    async def extract(
        self, user_text: str, assistant_text: str
    ) -> list[CandidateMemory]:
        if self._max == 0:
            return []
        messages = [
            ChatMessage(role=Role.SYSTEM, content=_INSTRUCTIONS),
            ChatMessage(
                role=Role.USER,
                content=f"User said: {user_text}\n\nAssistant replied: {assistant_text}",
            ),
        ]
        try:
            extracted = await generate_structured(
                self._router, "fast", messages, ExtractedMemories
            )
        except LLMError as exc:
            logger.warning("Memory extraction failed (skipping this exchange): {}", exc)
            return []
        return extracted.memories[: self._max]
