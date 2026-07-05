"""Coordinator — plans a goal, runs the steps in dependency order, synthesizes.

Each step is dispatched to its named specialist with the outputs of the steps
it depends on injected as context. A final synthesis pass turns the collected
step outputs into one answer for the user.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from loguru import logger

from assistant.agents.base import AgentBudget, BaseAgent
from assistant.agents.events import PlanCreatedEvent
from assistant.agents.planner import Plan, Planner, PlanStep
from assistant.agents.runtime import AgentRuntime
from assistant.core.events.bus import EventBus
from assistant.llm.base import LLMRequest
from assistant.llm.router import ModelRouter
from assistant.models.messages import ChatMessage, Role


def topological_order(steps: list[PlanStep]) -> list[PlanStep]:
    """Order steps so dependencies come first; on a cycle, fall back to id order."""
    by_id = {step.id: step for step in steps}
    ordered: list[PlanStep] = []
    visited: set[int] = set()
    visiting: set[int] = set()

    def visit(step_id: int) -> None:
        if step_id in visited or step_id not in by_id:
            return
        if step_id in visiting:
            return  # cycle: break it
        visiting.add(step_id)
        for dep in by_id[step_id].depends_on:
            visit(dep)
        visiting.discard(step_id)
        visited.add(step_id)
        ordered.append(by_id[step_id])

    for step in sorted(steps, key=lambda s: s.id):
        visit(step.id)
    return ordered


class Coordinator:
    def __init__(
        self,
        router: ModelRouter,
        runtime: AgentRuntime,
        agents: dict[str, BaseAgent],
        planner: Planner,
        bus: EventBus,
        budget: AgentBudget,
    ) -> None:
        self._router = router
        self._runtime = runtime
        self._agents = agents
        self._planner = planner
        self._bus = bus
        self._budget = budget

    async def run(self, goal: str, correlation_id: UUID | None = None) -> str:
        correlation_id = correlation_id or uuid4()
        plan = await self._planner.plan(goal)
        await self._bus.publish(
            PlanCreatedEvent(
                source="agents",
                correlation_id=correlation_id,
                goal=goal,
                step_count=len(plan.steps),
            )
        )
        logger.info("Plan for {!r}: {} step(s)", goal[:60], len(plan.steps))

        outputs: dict[int, str] = {}
        for step in topological_order(plan.steps):
            agent = self._agents.get(step.agent) or next(iter(self._agents.values()))
            context = "\n\n".join(
                f"[step {dep}] {outputs[dep]}"
                for dep in step.depends_on
                if dep in outputs
            )
            task = step.description
            if context:
                task += f"\n\nUse this context from earlier steps:\n{context}"
            result = await self._runtime.run(agent, task, self._budget, correlation_id)
            outputs[step.id] = result.output

        return await self._synthesize(goal, plan, outputs)

    async def _synthesize(self, goal: str, plan: Plan, outputs: dict[int, str]) -> str:
        if len(outputs) == 1:
            return next(iter(outputs.values()))
        transcript = "\n\n".join(
            f"Step {step.id} ({step.agent}): {step.description}\n"
            f"Result: {outputs.get(step.id, '(none)')}"
            for step in plan.steps
        )
        request = LLMRequest(
            messages=[
                ChatMessage(
                    role=Role.SYSTEM,
                    content=(
                        "Combine the results of the completed steps into one clear, "
                        "direct answer to the user's goal. Do not mention steps or agents."
                    ),
                ),
                ChatMessage(
                    role=Role.USER,
                    content=f"Goal: {goal}\n\nStep results:\n{transcript}",
                ),
            ],
            max_tokens=1024,
        )
        response = await self._router.complete("chat", request)
        return response.message.content or transcript
