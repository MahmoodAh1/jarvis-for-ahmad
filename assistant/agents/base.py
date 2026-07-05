"""BaseAgent — a focused, headless tool-calling loop.

An agent is a scoped brain: its own system prompt, a subset of the tool
registry (chosen by name prefix), a model role, and a budget. Unlike the
orchestrator it does not stream to the user or touch memory — it runs a task
to completion and returns an AgentResult. Tool calls still pass through the
shared ToolExecutor, so the security gate and audit log apply to agents too.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID, uuid4

from loguru import logger

from assistant.brain.tool_executor import ToolExecutor
from assistant.llm.base import LLMRequest, RoleName
from assistant.llm.router import ModelRouter
from assistant.models.messages import ChatMessage, Role, TokenUsage
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry


@dataclass(frozen=True)
class AgentBudget:
    max_steps: int = 8
    max_cost_usd: float = 0.5
    timeout_s: float = 180.0


@dataclass
class AgentResult:
    agent: str
    success: bool
    output: str
    steps: int
    usage: TokenUsage


class BaseAgent(ABC):
    #: LLM role this agent uses ("chat" or "fast").
    model_role: RoleName = "chat"

    def __init__(
        self,
        name: str,
        router: ModelRouter,
        tools: ToolRegistry,
        executor: ToolExecutor,
    ) -> None:
        self.name = name
        self._router = router
        self._tools = tools
        self._executor = executor

    @abstractmethod
    def system_prompt(self) -> str: ...

    @abstractmethod
    def tool_names(self, available: list[str]) -> list[str]:
        """Choose which of the available tool names this agent may use."""

    def _allowed_specs(self) -> list[ToolSpec]:
        allowed = set(self.tool_names(self._tools.names()))
        return [spec for spec in self._tools.specs() if spec.name in allowed]

    async def run(
        self, task: str, budget: AgentBudget, correlation_id: UUID | None = None
    ) -> AgentResult:
        correlation_id = correlation_id or uuid4()
        specs = self._allowed_specs()
        messages: list[ChatMessage] = [
            ChatMessage(role=Role.SYSTEM, content=self.system_prompt()),
            ChatMessage(role=Role.USER, content=task),
        ]
        usage = TokenUsage()

        for step in range(budget.max_steps + 1):
            # Final iteration disables tools so the agent must produce an answer.
            allow_tools = step < budget.max_steps and bool(specs)
            over_budget = usage.cost_usd > budget.max_cost_usd
            request = LLMRequest(
                messages=messages,
                tools=[] if (over_budget or not allow_tools) else specs,
            )
            response = await self._router.complete(self.model_role, request)
            usage += response.usage
            messages.append(response.message)

            if not response.message.tool_calls:
                return AgentResult(
                    self.name, True, response.message.content or "", step + 1, usage
                )
            if over_budget:
                logger.warning("Agent {} exceeded its cost budget", self.name)

            for call in response.message.tool_calls:
                result = await self._executor.run(call, correlation_id)
                messages.append(
                    ChatMessage(
                        role=Role.TOOL, content=result.content, tool_call_id=call.id
                    )
                )

        # Budget exhausted without a final text answer.
        last = next(
            (
                m.content
                for m in reversed(messages)
                if m.role is Role.ASSISTANT and m.content
            ),
            "",
        )
        return AgentResult(
            self.name,
            False,
            last or "(no answer within budget)",
            budget.max_steps,
            usage,
        )
