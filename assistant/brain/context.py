"""Builds the message context for each turn.

Layout: system prompt (identity, behavior, live date) + conversation window
+ the new user message. The memory milestone inserts a "what you remember"
block between the system prompt and the history.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from assistant.config.settings import AppSettings
from assistant.models.messages import ChatMessage, Role

_TEMPLATE_PATH = Path(__file__).parent / "prompts" / "system.md"


class ContextBuilder:
    def __init__(self, settings: AppSettings) -> None:
        self._settings = settings
        self._template = _TEMPLATE_PATH.read_text(encoding="utf-8")

    def build(self, history: list[ChatMessage], user_text: str) -> list[ChatMessage]:
        system = self._template.format(
            name=self._settings.app.name,
            now=datetime.now().strftime("%A, %B %d %Y, %H:%M"),
            profile=self._settings.app.profile,
        )
        return [
            ChatMessage(role=Role.SYSTEM, content=system),
            *history,
            ChatMessage(role=Role.USER, content=user_text),
        ]
