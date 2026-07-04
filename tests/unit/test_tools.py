"""Tool registry: registration guards and never-raise execution."""

from __future__ import annotations

import asyncio

import pytest

from assistant.core.errors import ToolError
from assistant.models.messages import ToolCall
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry


def _spec(name: str = "testing.echo") -> ToolSpec:
    return ToolSpec(name=name, description="Echo a value")


async def _echo(value: str = "") -> str:
    return f"echo:{value}"


def test_register_and_list() -> None:
    registry = ToolRegistry()
    registry.register(_spec(), _echo)
    assert "testing.echo" in registry
    assert registry.names() == ["testing.echo"]
    assert registry.specs()[0].name == "testing.echo"


def test_duplicate_name_rejected() -> None:
    registry = ToolRegistry()
    registry.register(_spec(), _echo)
    with pytest.raises(ToolError, match="already registered"):
        registry.register(_spec(), _echo)


def test_sync_handler_rejected() -> None:
    registry = ToolRegistry()

    def sync_handler(value: str = "") -> str:
        return value

    with pytest.raises(ToolError, match="async"):
        registry.register(_spec(), sync_handler)  # type: ignore[arg-type]


async def test_execute_success() -> None:
    registry = ToolRegistry()
    registry.register(_spec(), _echo)
    result = await registry.execute(
        ToolCall(id="1", name="testing.echo", arguments={"value": "hi"}), timeout_s=5
    )
    assert result.content == "echo:hi"
    assert result.is_error is False
    assert result.tool_call_id == "1"


async def test_unknown_tool_is_error_result() -> None:
    registry = ToolRegistry()
    registry.register(_spec(), _echo)
    result = await registry.execute(
        ToolCall(id="1", name="testing.missing", arguments={}), timeout_s=5
    )
    assert result.is_error
    assert "testing.missing" in result.content
    assert "testing.echo" in result.content  # available tools listed for the model


async def test_bad_arguments_is_error_result() -> None:
    registry = ToolRegistry()
    registry.register(_spec(), _echo)
    result = await registry.execute(
        ToolCall(id="1", name="testing.echo", arguments={"nope": 1}), timeout_s=5
    )
    assert result.is_error
    assert "Invalid arguments" in result.content


async def test_handler_exception_is_error_result() -> None:
    registry = ToolRegistry()

    async def broken() -> str:
        raise RuntimeError("kaboom")

    registry.register(_spec("testing.broken"), broken)
    result = await registry.execute(
        ToolCall(id="1", name="testing.broken", arguments={}), timeout_s=5
    )
    assert result.is_error
    assert "kaboom" in result.content


async def test_timeout_is_error_result() -> None:
    registry = ToolRegistry()

    async def slow() -> str:
        await asyncio.sleep(60)
        return "never"

    registry.register(_spec("testing.slow"), slow)
    result = await registry.execute(
        ToolCall(id="1", name="testing.slow", arguments={}), timeout_s=0.05
    )
    assert result.is_error
    assert "timed out" in result.content
