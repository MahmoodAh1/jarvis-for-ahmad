"""MultiAgentSystem — wires the team together and exposes it as one tool.

Escalation is deliberately modeled as a tool (``task.delegate``) rather than a
separate classifier: the main brain already reasons about which tool fits, so
it delegates a genuinely multi-step goal by calling this tool, and handles
everything else itself. This avoids a per-turn classification cost and keeps
one decision-maker.
"""

from __future__ import annotations

from assistant.agents.base import AgentBudget, BaseAgent
from assistant.agents.coding import CodingAgent
from assistant.agents.coordinator import Coordinator
from assistant.agents.execution import ExecutionAgent
from assistant.agents.planner import Planner
from assistant.agents.research import ResearchAgent
from assistant.agents.runtime import AgentRuntime
from assistant.brain.tool_executor import ToolExecutor
from assistant.config.settings import AgentSettings
from assistant.core.events.bus import EventBus
from assistant.llm.router import ModelRouter
from assistant.models.tools import PermissionTier, ToolSpec
from assistant.tools.registry import ToolRegistry

_DELEGATE_DESCRIPTION = (
    "Delegate a complex, multi-step goal to a team of specialist agents "
    "(research, coding, execution). Use this only when a request needs several "
    "distinct steps — e.g. researching something AND then acting on it, or a task "
    "spanning multiple tools and stages. For a single question or action, use the "
    "direct tools instead. Returns the team's final combined result."
)


class MultiAgentSystem:
    def __init__(
        self,
        router: ModelRouter,
        tools: ToolRegistry,
        bus: EventBus,
        settings: AgentSettings,
        executor: ToolExecutor,
    ) -> None:
        self._settings = settings
        self._budget = AgentBudget(
            max_steps=settings.max_steps,
            max_cost_usd=settings.max_cost_usd,
            timeout_s=settings.timeout_s,
        )
        agents: dict[str, BaseAgent] = {
            "research": ResearchAgent("research", router, tools, executor),
            "coding": CodingAgent("coding", router, tools, executor),
            "execution": ExecutionAgent("execution", router, tools, executor),
        }
        self._coordinator = Coordinator(
            router,
            AgentRuntime(bus),
            agents,
            Planner(router, settings.planner_role),
            bus,
            self._budget,
        )

    async def delegate(self, goal: str) -> str:
        return await self._coordinator.run(goal)

    def register_tool(self, registry: ToolRegistry) -> None:
        async def delegate_task(goal: str) -> str:
            return await self.delegate(goal)

        registry.register(
            ToolSpec(
                name="task.delegate",
                description=_DELEGATE_DESCRIPTION,
                parameters_schema={
                    "type": "object",
                    "properties": {"goal": {"type": "string"}},
                    "required": ["goal"],
                },
                tier=PermissionTier.LOW,
            ),
            delegate_task,
        )
