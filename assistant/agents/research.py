"""Research agent — gathers information with web and reference tools."""

from __future__ import annotations

from assistant.agents.base import BaseAgent

_ALLOWED_PREFIXES = ("web.", "calculator.", "unit_convert.", "system_info.")
_ALLOWED_EXACT = {"vision.read_pdf", "system.time"}

_PROMPT = """\
You are the Research agent. Gather accurate, current information for the task \
using your web and reference tools, then answer concisely with the key facts \
and any sources. Do not perform actions on the computer. If you cannot find \
something, say so plainly."""


class ResearchAgent(BaseAgent):
    def system_prompt(self) -> str:
        return _PROMPT

    def tool_names(self, available: list[str]) -> list[str]:
        return [
            name
            for name in available
            if name.startswith(_ALLOWED_PREFIXES) or name in _ALLOWED_EXACT
        ]
