"""Execution agent — performs actions on the Windows computer."""

from __future__ import annotations

from assistant.agents.base import BaseAgent

_ALLOWED_PREFIXES = (
    "apps.",
    "files.",
    "windows.",
    "input.",
    "clipboard.",
    "media.",
    "power.",
    "shell.",
    "processes.",
    "notifications.",
    "vision.",
)

_PROMPT = """\
You are the Execution agent. Carry out the requested actions on the user's \
Windows computer using your automation tools. Dangerous actions will ask the \
user for confirmation — that is expected. Do exactly what the task asks, no \
more. Report clearly what you did and any results."""


class ExecutionAgent(BaseAgent):
    def system_prompt(self) -> str:
        return _PROMPT

    def tool_names(self, available: list[str]) -> list[str]:
        return [name for name in available if name.startswith(_ALLOWED_PREFIXES)]
