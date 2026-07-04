"""Context builder and conversation windowing."""

from __future__ import annotations

from pathlib import Path

import pytest

from assistant.brain.context import ContextBuilder
from assistant.brain.conversation import Conversation
from assistant.config.loader import load_settings
from assistant.config.settings import AppSettings
from assistant.models.messages import ChatMessage, Role, ToolCall

REPO_CONFIG = Path(__file__).resolve().parents[2] / "config"


@pytest.fixture
def settings() -> AppSettings:
    return load_settings(config_dir=REPO_CONFIG)


def test_context_layout(settings: AppSettings) -> None:
    builder = ContextBuilder(settings)
    history = [
        ChatMessage(role=Role.USER, content="earlier question"),
        ChatMessage(role=Role.ASSISTANT, content="earlier answer"),
    ]
    messages = builder.build(history, "new question")

    assert messages[0].role is Role.SYSTEM
    assert "Jarvis" in (messages[0].content or "")
    assert "202" in (messages[0].content or "")  # live date injected
    assert [m.content for m in messages[1:]] == [
        "earlier question",
        "earlier answer",
        "new question",
    ]
    assert messages[-1].role is Role.USER


def test_memory_block_rendered_between_system_and_history(
    settings: AppSettings,
) -> None:
    from assistant.models.memory import MemoryRecord, MemoryType

    builder = ContextBuilder(settings)
    memories = [
        MemoryRecord(
            type=MemoryType.SEMANTIC,
            content="user runs an AI services company",
            importance=8,
        )
    ]
    messages = builder.build([], "hello", memories=memories)
    assert messages[1].role is Role.SYSTEM
    assert "What you remember" in (messages[1].content or "")
    assert "AI services company" in (messages[1].content or "")
    # without memories there is no second system message
    assert len(builder.build([], "hello")) == 2


def test_window_returns_recent_messages() -> None:
    conversation = Conversation()
    for i in range(10):
        conversation.extend(
            [
                ChatMessage(role=Role.USER, content=f"q{i}"),
                ChatMessage(role=Role.ASSISTANT, content=f"a{i}"),
            ]
        )
    window = conversation.window(4)
    assert [m.content for m in window] == ["q8", "a8", "q9", "a9"]


def test_window_never_starts_mid_tool_exchange() -> None:
    conversation = Conversation()
    conversation.extend(
        [
            ChatMessage(role=Role.USER, content="q1"),
            ChatMessage(
                role=Role.ASSISTANT,
                tool_calls=[ToolCall(id="1", name="testing.echo")],
            ),
            ChatMessage(role=Role.TOOL, content="result", tool_call_id="1"),
            ChatMessage(role=Role.ASSISTANT, content="a1"),
            ChatMessage(role=Role.USER, content="q2"),
            ChatMessage(role=Role.ASSISTANT, content="a2"),
        ]
    )
    # A window of 5 would start at the assistant tool-call message — invalid.
    window = conversation.window(5)
    assert window[0].role is Role.USER
    assert window[0].content == "q2"


def test_window_empty_when_no_user_message_in_range() -> None:
    conversation = Conversation()
    conversation.extend([ChatMessage(role=Role.ASSISTANT, content="orphan")])
    assert conversation.window(10) == []
