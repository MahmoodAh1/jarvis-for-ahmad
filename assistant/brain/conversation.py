"""In-memory conversation state.

SQLite persistence arrives with the memory milestone; the windowing logic
here is what the context builder uses either way.
"""

from __future__ import annotations

from assistant.models.messages import ChatMessage, Role


class Conversation:
    def __init__(self) -> None:
        self.messages: list[ChatMessage] = []

    def extend(self, messages: list[ChatMessage]) -> None:
        self.messages.extend(messages)

    def window(self, max_messages: int) -> list[ChatMessage]:
        """The most recent messages, never starting mid-tool-exchange.

        A window that opens on an orphaned tool result (or an assistant
        tool-call whose results were trimmed) is invalid for every provider,
        so the window always starts at a user message.
        """
        recent = self.messages[-max_messages:]
        for index, message in enumerate(recent):
            if message.role is Role.USER:
                return recent[index:]
        return []
