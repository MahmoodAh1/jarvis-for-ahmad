"""AgentRuntime — runs an agent with a wall-clock timeout and lifecycle events.

Step and cost budgets are enforced inside the agent loop; the timeout is
enforced here. Started/completed events are published so the coordinator, UI,
and audit can observe agent activity.
"""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

from loguru import logger

from assistant.agents.base import AgentBudget, AgentResult, BaseAgent
from assistant.agents.events import AgentTaskCompletedEvent, AgentTaskStartedEvent
from assistant.core.events.bus import EventBus
from assistant.models.messages import TokenUsage

_PREVIEW = 200


class AgentRuntime:
    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._active: set[str] = set()

    @property
    def active(self) -> set[str]:
        return set(self._active)

    async def run(
        self,
        agent: BaseAgent,
        task: str,
        budget: AgentBudget,
        correlation_id: UUID | None = None,
    ) -> AgentResult:
        correlation_id = correlation_id or uuid4()
        self._active.add(agent.name)
        await self._bus.publish(
            AgentTaskStartedEvent(
                source="agents",
                correlation_id=correlation_id,
                agent=agent.name,
                task=task,
            )
        )
        try:
            result = await asyncio.wait_for(
                agent.run(task, budget, correlation_id), budget.timeout_s
            )
        except TimeoutError:
            logger.warning("Agent {} timed out after {}s", agent.name, budget.timeout_s)
            result = AgentResult(
                agent.name,
                False,
                f"(timed out after {budget.timeout_s:g}s)",
                0,
                TokenUsage(),
            )
        except Exception as exc:
            logger.exception("Agent {} crashed", agent.name)
            result = AgentResult(
                agent.name, False, f"(agent error: {exc})", 0, TokenUsage()
            )
        finally:
            self._active.discard(agent.name)

        await self._bus.publish(
            AgentTaskCompletedEvent(
                source="agents",
                correlation_id=correlation_id,
                agent=agent.name,
                success=result.success,
                steps=result.steps,
                preview=result.output[:_PREVIEW],
            )
        )
        return result
