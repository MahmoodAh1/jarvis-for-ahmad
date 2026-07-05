"""Multi-agent system: agent loop, budget, runtime, topo order, coordinator."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from assistant.agents.base import AgentBudget, BaseAgent
from assistant.agents.coordinator import Coordinator, topological_order
from assistant.agents.planner import Plan, PlanStep
from assistant.agents.runtime import AgentRuntime
from assistant.brain.tool_executor import ToolExecutor
from assistant.core.events.bus import EventBus
from assistant.llm.base import FinishReason, LLMRequest, LLMResponse
from assistant.models.events import Event
from assistant.models.messages import ChatMessage, Role, TokenUsage, ToolCall
from assistant.models.tools import PermissionTier, ToolSpec
from assistant.tools.registry import ToolRegistry

# --- topological order --------------------------------------------------------


def _steps(*specs: tuple[int, list[int]]) -> list[PlanStep]:
    return [
        PlanStep(id=i, description=f"step {i}", agent="research", depends_on=deps)
        for i, deps in specs
    ]


def test_topological_order_respects_dependencies() -> None:
    steps = _steps((1, [3]), (2, [1]), (3, []))
    order = [s.id for s in topological_order(steps)]
    assert order.index(3) < order.index(1) < order.index(2)


def test_topological_order_handles_cycles() -> None:
    steps = _steps((1, [2]), (2, [1]))
    order = [s.id for s in topological_order(steps)]
    assert set(order) == {1, 2}  # both present, no infinite loop


# --- fakes --------------------------------------------------------------------


class ScriptedRouter:
    """Returns queued responses; records the requests it received."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = responses
        self.requests: list[LLMRequest] = []

    async def complete(self, role: str, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return self._responses[min(len(self.requests) - 1, len(self._responses) - 1)]


def _text_response(text: str) -> LLMResponse:
    return LLMResponse(
        message=ChatMessage(role=Role.ASSISTANT, content=text),
        usage=TokenUsage(input_tokens=5, output_tokens=5),
        model="m",
        provider="fake",
        finish_reason=FinishReason.STOP,
    )


def _tool_response(name: str, call_id: str) -> LLMResponse:
    return LLMResponse(
        message=ChatMessage(role=Role.ASSISTANT, tool_calls=[ToolCall(id=call_id, name=name)]),
        usage=TokenUsage(input_tokens=5, output_tokens=5),
        model="m",
        provider="fake",
        finish_reason=FinishReason.TOOL_CALLS,
    )


class DemoAgent(BaseAgent):
    def system_prompt(self) -> str:
        return "You are a test agent."

    def tool_names(self, available: list[str]) -> list[str]:
        return [n for n in available if n.startswith("testing.")]


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    bus = EventBus()
    yield bus
    await bus.stop()


def _registry_with_echo() -> ToolRegistry:
    registry = ToolRegistry()

    async def echo(value: str = "ok") -> str:
        return f"echo:{value}"

    registry.register(
        ToolSpec(name="testing.echo", description="echo", tier=PermissionTier.SAFE),
        echo,
    )
    return registry


# --- agent loop ---------------------------------------------------------------


async def test_agent_plain_answer(bus: EventBus) -> None:
    registry = _registry_with_echo()
    router = ScriptedRouter([_text_response("done thinking")])
    agent = DemoAgent("demo", router, registry, ToolExecutor(registry, bus, timeout_s=5))  # type: ignore[arg-type]
    result = await agent.run("do a thing", AgentBudget())
    assert result.success
    assert result.output == "done thinking"
    assert result.steps == 1
    # Agent was offered only its namespaced tools.
    assert [t.name for t in router.requests[0].tools] == ["testing.echo"]


async def test_agent_uses_tools_then_answers(bus: EventBus) -> None:
    registry = _registry_with_echo()
    router = ScriptedRouter(
        [_tool_response("testing.echo", "c1"), _text_response("the echo said ok")]
    )
    agent = DemoAgent("demo", router, registry, ToolExecutor(registry, bus, timeout_s=5))  # type: ignore[arg-type]
    result = await agent.run("use the tool", AgentBudget())
    assert result.success
    assert "the echo said ok" in result.output
    tool_msgs = [m for m in router.requests[1].messages if m.role is Role.TOOL]
    assert tool_msgs and tool_msgs[0].content == "echo:ok"


async def test_agent_stops_at_step_budget(bus: EventBus) -> None:
    registry = _registry_with_echo()
    # Always asks for a tool; the loop must still terminate.
    router = ScriptedRouter([_tool_response("testing.echo", "c1")])
    agent = DemoAgent("demo", router, registry, ToolExecutor(registry, bus, timeout_s=5))  # type: ignore[arg-type]
    result = await agent.run("loop", AgentBudget(max_steps=3))
    assert not result.success
    # 3 tool rounds + 1 forced tools-disabled call.
    assert len(router.requests) == 4
    assert router.requests[-1].tools == []


# --- runtime ------------------------------------------------------------------


async def test_runtime_publishes_events(bus: EventBus) -> None:
    registry = _registry_with_echo()
    router = ScriptedRouter([_text_response("ok")])
    agent = DemoAgent("demo", router, registry, ToolExecutor(registry, bus, timeout_s=5))  # type: ignore[arg-type]
    events: list[Event] = []
    bus.subscribe("agent.task.*", lambda e: _collect(events, e))

    result = await AgentRuntime(bus).run(agent, "task", AgentBudget())
    assert result.success
    for _ in range(20):
        await asyncio.sleep(0)
    topics = [e.topic for e in events]
    assert "agent.task.started" in topics
    assert "agent.task.completed" in topics


async def test_runtime_enforces_timeout(bus: EventBus) -> None:
    class SlowAgent(DemoAgent):
        async def run(self, task, budget, correlation_id=None):  # type: ignore[override]
            await asyncio.sleep(60)
            raise AssertionError("should have timed out")

    registry = _registry_with_echo()
    agent = SlowAgent(
        "slow", ScriptedRouter([]), registry, ToolExecutor(registry, bus, timeout_s=5)
    )  # type: ignore[arg-type]
    result = await AgentRuntime(bus).run(agent, "task", AgentBudget(timeout_s=0.05))
    assert not result.success
    assert "timed out" in result.output


# --- coordinator --------------------------------------------------------------


class StubPlanner:
    def __init__(self, plan: Plan) -> None:
        self._plan = plan

    async def plan(self, goal: str) -> Plan:
        return self._plan


class RecordingRuntime:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def run(self, agent, task, budget, correlation_id=None):
        from assistant.agents.base import AgentResult

        self.calls.append((agent.name, task))
        return AgentResult(agent.name, True, f"{agent.name} did: {task[:40]}", 1, TokenUsage())


async def test_coordinator_runs_steps_in_order_with_context(bus: EventBus) -> None:
    plan = Plan(
        steps=[
            PlanStep(id=1, description="gather facts", agent="research", depends_on=[]),
            PlanStep(id=2, description="write it up", agent="coding", depends_on=[1]),
        ]
    )
    runtime = RecordingRuntime()
    agents = {
        name: DemoAgent(
            name,
            ScriptedRouter([]),
            _registry_with_echo(),
            ToolExecutor(_registry_with_echo(), bus, timeout_s=5),
        )
        for name in ("research", "coding", "execution")
    }
    router = ScriptedRouter([_text_response("final combined answer")])
    coordinator = Coordinator(
        router,
        runtime,
        agents,
        StubPlanner(plan),
        bus,
        AgentBudget(),  # type: ignore[arg-type]
    )

    answer = await coordinator.run("do a two-step thing")
    assert answer == "final combined answer"
    assert [name for name, _task in runtime.calls] == ["research", "coding"]
    # Step 2's task carries step 1's output as context.
    assert "research did:" in runtime.calls[1][1]


async def test_coordinator_single_step_skips_synthesis(bus: EventBus) -> None:
    plan = Plan(steps=[PlanStep(id=1, description="one thing", agent="research")])
    runtime = RecordingRuntime()
    agents = {
        "research": DemoAgent(
            "research",
            ScriptedRouter([]),
            _registry_with_echo(),
            ToolExecutor(_registry_with_echo(), bus, timeout_s=5),
        )
    }
    router = ScriptedRouter([_text_response("should not be called")])
    coordinator = Coordinator(router, runtime, agents, StubPlanner(plan), bus, AgentBudget())  # type: ignore[arg-type]

    answer = await coordinator.run("simple goal")
    assert "research did:" in answer
    assert router.requests == []  # no synthesis LLM call for a single step


def _collect(events: list[Event], event: Event):
    async def _add() -> None:
        events.append(event)

    return _add()
