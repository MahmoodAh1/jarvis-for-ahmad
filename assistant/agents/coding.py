"""Coding agent — writes and analyzes code and text."""

from __future__ import annotations

from assistant.agents.base import BaseAgent

_ALLOWED_EXACT = {
    "files.read_text",
    "files.search",
    "files.info",
    "calculator.evaluate",
    "clipboard.get",
}

_PROMPT = """\
You are the Coding agent. Write, explain, review, or debug code and text. You \
may read files and search the filesystem to understand context, but you do not \
modify files or run commands — return code and explanations as your answer for \
the execution agent or the user to act on. Prefer clear, correct, idiomatic code."""


class CodingAgent(BaseAgent):
    def system_prompt(self) -> str:
        return _PROMPT

    def tool_names(self, available: list[str]) -> list[str]:
        return [name for name in available if name in _ALLOWED_EXACT]
