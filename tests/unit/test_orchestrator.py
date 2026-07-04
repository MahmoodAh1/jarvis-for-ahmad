"""Orchestrator: tool loop, streaming, forced final answer, bus events."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from assistant.brain.events import RESPONSE_COMPLETED, TOOL_COMPLETED
from assistant.brain.orchestrator import Orchestrator
from assistant.config.loader import load_settings
from assistant.config.settings import AppSettings
from assistant.core.events.bus import EventBus
from assistant.llm.base import FinishReason, LLMRequest, LLMResponse, StreamChunk
from assistant.models.events import Event
from assistant.models.messages import ChatMessage, Role, TokenUsage, ToolCall
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry

REPO_CONFIG = Path(__file__).resolve().parents[2] / "config"


def _text_turn(text: str) -> list[StreamChunk]:
    message = ChatMessage(role=Role.ASSISTANT, content=text)
    return [
        StreamChunk(delta=text),
        StreamChunk(
            response=LLMResponse(
                message=message,
                usage=TokenUsage(),
                model="m",
                provider="fake",
                finish_reason=FinishReason.STOP,
            )
        ),
    ]


def _tool_turn(
    name: str, arguments: dict[str, object], call_id: str
) -> list[StreamChunk]:
    message = ChatMessage(
        role=Role.ASSISTANT,
        tool_calls=[ToolCall(id=call_id, name=name, arguments=dict(arguments))],
    )
    return [
        StreamChunk(
            response=LLMResponse(
                message=message,
                usage=TokenUsage(),
                model="m",
                provider="fake",
                finish_reason=FinishReason.TOOL_CALLS,
            )
        )
    ]


class ScriptedRouter:
    def __init__(self, turns: list[list[StreamChunk]]) -> None:
        self._turns = turns
        self.requests: list[LLMRequest] = []

    async def stream(
        self, role: str, request: LLMRequest
    ) -> AsyncIterator[StreamChunk]:
        self.requests.append(request)
        for chunk in self._turns[len(self.requests) - 1]:
            yield chunk


@pytest.fixture
def settings() -> AppSettings:
    return load_settings(config_dir=REPO_CONFIG)


@pytest.fixture
async def bus() -> EventBus:
    bus = EventBus()
    yield bus
    await bus.stop()


def _registry() -> ToolRegistry:
    registry = ToolRegistry()

    async def echo(value: str = "") -> str:
        return f"echo:{value}"

    registry.register(ToolSpec(name="testing.echo", description="Echo"), echo)
    return registry


async def _events_settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


async def test_plain_text_turn(settings: AppSettings, bus: EventBus) -> None:
    router = ScriptedRouter([_text_turn("Hello there.")])
    orchestrator = Orchestrator(settings, router, _registry(), bus)  # type: ignore[arg-type]

    reply = await orchestrator.run_turn("hi")
    assert reply == "Hello there."
    assert len(router.requests) == 1
    assert [t.name for t in router.requests[0].tools] == ["testing.echo"]
    roles = [m.role for m in orchestrator.conversation.messages]
    assert roles == [Role.USER, Role.ASSISTANT]


async def test_tool_round_trip(settings: AppSettings, bus: EventBus) -> None:
    router = ScriptedRouter(
        [
            _tool_turn("testing.echo", {"value": "42"}, "c1"),
            _text_turn("The echo says 42."),
        ]
    )
    orchestrator = Orchestrator(settings, router, _registry(), bus)  # type: ignore[arg-type]

    events: list[Event] = []

    async def listen(event: Event) -> None:
        events.append(event)

    bus.subscribe("tool.*", listen)
    bus.subscribe("brain.*", listen)

    reply = await orchestrator.run_turn("run the echo")
    assert reply == "The echo says 42."

    # Second request must contain the tool result for the model to read.
    followup = router.requests[1].messages
    tool_messages = [m for m in followup if m.role is Role.TOOL]
    assert len(tool_messages) == 1
    assert tool_messages[0].content == "echo:42"
    assert tool_messages[0].tool_call_id == "c1"

    # Conversation history committed in order.
    roles = [m.role for m in orchestrator.conversation.messages]
    assert roles == [Role.USER, Role.ASSISTANT, Role.TOOL, Role.ASSISTANT]

    await _events_settle()
    topics = [e.topic for e in events]
    assert TOOL_COMPLETED in topics
    assert RESPONSE_COMPLETED in topics
    completed = next(e for e in events if e.topic == TOOL_COMPLETED)
    assert getattr(completed, "is_error", None) is False


async def test_tool_error_fed_back_to_model(
    settings: AppSettings, bus: EventBus
) -> None:
    router = ScriptedRouter(
        [
            _tool_turn("testing.missing", {}, "c1"),
            _text_turn("That tool doesn't exist."),
        ]
    )
    orchestrator = Orchestrator(settings, router, _registry(), bus)  # type: ignore[arg-type]
    reply = await orchestrator.run_turn("use a bad tool")
    assert reply == "That tool doesn't exist."
    tool_message = next(m for m in router.requests[1].messages if m.role is Role.TOOL)
    assert "Unknown tool" in (tool_message.content or "")


async def test_runaway_tool_loop_forces_final_answer(
    settings: AppSettings, bus: EventBus
) -> None:
    settings.brain.max_tool_iterations = 2
    router = ScriptedRouter(
        [
            _tool_turn("testing.echo", {"value": "1"}, "c1"),
            _tool_turn("testing.echo", {"value": "2"}, "c2"),
            _text_turn("Final answer."),
        ]
    )
    orchestrator = Orchestrator(settings, router, _registry(), bus)  # type: ignore[arg-type]

    reply = await orchestrator.run_turn("loop forever")
    assert reply == "Final answer."
    assert len(router.requests) == 3
    assert router.requests[0].tools and router.requests[1].tools
    assert router.requests[2].tools == []  # final call is tools-disabled


async def test_memory_hooks_retrieve_and_post_turn(
    settings: AppSettings, bus: EventBus
) -> None:
    from assistant.models.memory import MemoryRecord, MemoryType

    class FakeMemory:
        def __init__(self) -> None:
            self.queries: list[str] = []
            self.post_turns: list[tuple[str, str]] = []

        async def retrieve(self, query: str, top_k: int | None = None):
            self.queries.append(query)
            return [
                MemoryRecord(
                    type=MemoryType.SEMANTIC, content="user prefers uv", importance=7
                )
            ]

        def schedule_post_turn(self, user_text, assistant_text, turn_messages):
            self.post_turns.append((user_text, assistant_text))

    memory = FakeMemory()
    router = ScriptedRouter([_text_turn("Using uv, as you prefer.")])
    orchestrator = Orchestrator(
        settings, router, _registry(), bus, memory=memory  # type: ignore[arg-type]
    )
    reply = await orchestrator.run_turn("set up the project")

    assert memory.queries == ["set up the project"]
    memory_message = router.requests[0].messages[1]
    assert "user prefers uv" in (memory_message.content or "")
    assert memory.post_turns == [("set up the project", reply)]


async def test_history_carries_across_turns(
    settings: AppSettings, bus: EventBus
) -> None:
    router = ScriptedRouter([_text_turn("First."), _text_turn("Second.")])
    orchestrator = Orchestrator(settings, router, _registry(), bus)  # type: ignore[arg-type]
    await orchestrator.run_turn("one")
    await orchestrator.run_turn("two")

    second_request = router.requests[1].messages
    contents = [m.content for m in second_request]
    assert "one" in contents and "First." in contents and "two" in contents
