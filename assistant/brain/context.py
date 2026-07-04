"""Builds the message context for each turn.

Layout: system prompt (identity, behavior, live date) + retrieved-memories
block + conversation window + the new user message.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from assistant.config.settings import AppSettings
from assistant.models.memory import MemoryRecord
from assistant.models.messages import ChatMessage, Role

_TEMPLATE_PATH = Path(__file__).parent / "prompts" / "system.md"
_CHARS_PER_TOKEN = (
    4  # rough budget approximation; real tokenization isn't worth it here
)


class ContextBuilder:
    def __init__(self, settings: AppSettings) -> None:
        self._settings = settings
        self._template = _TEMPLATE_PATH.read_text(encoding="utf-8")

    def build(
        self,
        history: list[ChatMessage],
        user_text: str,
        memories: Sequence[MemoryRecord] = (),
    ) -> list[ChatMessage]:
        system = self._template.format(
            name=self._settings.app.name,
            now=datetime.now().strftime("%A, %B %d %Y, %H:%M"),
            profile=self._settings.app.profile,
        )
        messages = [ChatMessage(role=Role.SYSTEM, content=system)]
        memory_block = self._format_memories(memories)
        if memory_block:
            messages.append(ChatMessage(role=Role.SYSTEM, content=memory_block))
        messages.extend(history)
        messages.append(ChatMessage(role=Role.USER, content=user_text))
        return messages

    def _format_memories(self, memories: Sequence[MemoryRecord]) -> str | None:
        if not memories:
            return None
        budget_chars = self._settings.memory.context_token_budget * _CHARS_PER_TOKEN
        lines = ["What you remember about the user from previous sessions:"]
        used = len(lines[0])
        for record in memories:
            line = f"- [{record.type.value}] {record.content}"
            if used + len(line) > budget_chars:
                break
            lines.append(line)
            used += len(line)
        if len(lines) == 1:
            return None
        return "\n".join(lines)
