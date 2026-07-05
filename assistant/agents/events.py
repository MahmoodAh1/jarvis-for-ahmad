"""Agent bus events (agent.task.*) — the inter-agent communication channel."""

from __future__ import annotations

from assistant.models.events import Event

TASK_STARTED = "agent.task.started"
TASK_COMPLETED = "agent.task.completed"
PLAN_CREATED = "agent.plan.created"


class AgentTaskStartedEvent(Event):
    topic: str = TASK_STARTED
    agent: str
    task: str


class AgentTaskCompletedEvent(Event):
    topic: str = TASK_COMPLETED
    agent: str
    success: bool
    steps: int
    preview: str


class PlanCreatedEvent(Event):
    topic: str = PLAN_CREATED
    goal: str
    step_count: int
