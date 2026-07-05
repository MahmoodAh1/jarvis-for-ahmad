"""Planner — decomposes a goal into a small dependency-ordered task graph."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from assistant.llm.base import RoleName
from assistant.llm.router import ModelRouter
from assistant.llm.structured import generate_structured
from assistant.models.messages import ChatMessage, Role

AgentKind = Literal["research", "coding", "execution"]

_INSTRUCTIONS = """\
You are a planner for an AI assistant with a small team of specialist agents:

- research: searches the web, reads pages/PDFs, gathers and summarizes information.
- coding: writes, explains, or analyzes code and text; does calculations.
- execution: performs actions on the user's Windows computer (open/close apps,
  files, windows, input, clipboard, media, shell, notifications).

Break the user's goal into the FEWEST steps that accomplish it (1-6). Each step
names the one agent best suited to it and lists the ids of earlier steps whose
output it needs. Keep steps concrete and independently executable. If the goal
is simple, a single step is correct."""


class PlanStep(BaseModel):
    id: int = Field(ge=1)
    description: str = Field(min_length=1)
    agent: AgentKind
    depends_on: list[int] = Field(default_factory=list)


class Plan(BaseModel):
    steps: list[PlanStep] = Field(min_length=1)


class Planner:
    def __init__(self, router: ModelRouter, role: RoleName = "chat") -> None:
        self._router = router
        self._role = role

    async def plan(self, goal: str) -> Plan:
        messages = [
            ChatMessage(role=Role.SYSTEM, content=_INSTRUCTIONS),
            ChatMessage(role=Role.USER, content=f"Goal: {goal}"),
        ]
        return await generate_structured(self._router, self._role, messages, Plan)
