"""Domain model invariants."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from assistant.models.events import Event, EventPriority
from assistant.models.memory import MemoryRecord, MemoryType
from assistant.models.messages import ChatMessage, Role, TokenUsage, ToolCall
from assistant.models.plugin import PluginManifest
from assistant.models.tools import PermissionTier, ToolSpec


def _event() -> Event:
    return Event(topic="system.test", source="tests")


def test_event_is_immutable() -> None:
    event = _event()
    with pytest.raises(ValidationError):
        event.topic = "system.other"  # type: ignore[misc]


def test_event_rejects_wildcard_topics() -> None:
    with pytest.raises(ValidationError):
        Event(topic="voice.*", source="tests")


def test_event_defaults() -> None:
    event = _event()
    assert event.priority is EventPriority.NORMAL
    assert event.correlation_id is None


def test_high_tier_tool_must_confirm() -> None:
    with pytest.raises(ValidationError):
        ToolSpec(
            name="files.delete", description="Delete a file", tier=PermissionTier.HIGH
        )
    spec = ToolSpec(
        name="files.delete",
        description="Delete a file",
        tier=PermissionTier.HIGH,
        requires_confirmation=True,
    )
    assert spec.requires_confirmation


def test_tool_name_shape() -> None:
    with pytest.raises(ValidationError):
        ToolSpec(name="Files.Delete!", description="x")


def test_memory_importance_bounds() -> None:
    with pytest.raises(ValidationError):
        MemoryRecord(type=MemoryType.SEMANTIC, content="x", importance=11)
    record = MemoryRecord(type=MemoryType.SEMANTIC, content="x", importance=10)
    assert record.status.value == "active"


def test_tool_message_needs_call_id() -> None:
    with pytest.raises(ValidationError):
        ChatMessage(role=Role.TOOL, content="result")


def test_assistant_message_may_be_tool_calls_only() -> None:
    msg = ChatMessage(
        role=Role.ASSISTANT, tool_calls=[ToolCall(id="1", name="files.move")]
    )
    assert msg.content is None


def test_empty_message_rejected() -> None:
    with pytest.raises(ValidationError):
        ChatMessage(role=Role.USER)


def test_token_usage_adds() -> None:
    total = TokenUsage(input_tokens=10, output_tokens=5) + TokenUsage(
        input_tokens=1, output_tokens=2, cost_usd=0.5
    )
    assert total.total_tokens == 18
    assert total.cost_usd == 0.5


def test_manifest_version_validated() -> None:
    with pytest.raises(ValidationError):
        PluginManifest(name="spotify", version="one", description="x")


def test_manifest_permission_scopes_validated() -> None:
    with pytest.raises(ValidationError):
        PluginManifest(
            name="spotify",
            version="1.0.0",
            description="x",
            permissions=["Media Control!"],
        )
