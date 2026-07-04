"""Adapter translation functions (pure, no network)."""

from __future__ import annotations

from assistant.llm.adapters.anthropic_adapter import split_system, to_anthropic_messages
from assistant.llm.adapters.gemini_adapter import to_gemini_contents
from assistant.llm.adapters.openai_compat import to_openai_messages, to_openai_tools
from assistant.llm.base import unwire_tool_name, wire_tool_name
from assistant.models.messages import ChatMessage, Role, ToolCall
from assistant.models.tools import ToolSpec


def _conversation_with_tools() -> list[ChatMessage]:
    return [
        ChatMessage(role=Role.SYSTEM, content="You are Jarvis."),
        ChatMessage(role=Role.USER, content="Move the file."),
        ChatMessage(
            role=Role.ASSISTANT,
            tool_calls=[
                ToolCall(
                    id="tc1", name="files.move", arguments={"src": "a", "dst": "b"}
                ),
                ToolCall(id="tc2", name="files.list", arguments={}),
            ],
        ),
        ChatMessage(role=Role.TOOL, content="moved", tool_call_id="tc1"),
        ChatMessage(role=Role.TOOL, content="[]", tool_call_id="tc2"),
    ]


def test_tool_arguments_null_and_empty_treated_as_no_args() -> None:
    # Seen live on Groq: models emit JSON null / empty string for no-arg tools.
    from assistant.llm.adapters.openai_compat import _parse_tool_arguments

    assert _parse_tool_arguments("null") == {}
    assert _parse_tool_arguments("") == {}
    assert _parse_tool_arguments(None) == {}
    assert _parse_tool_arguments('{"a": 1}') == {"a": 1}


def test_tool_arguments_invalid_raise_provider_error() -> None:
    import pytest

    from assistant.core.errors import ProviderError
    from assistant.llm.adapters.openai_compat import _parse_tool_arguments

    with pytest.raises(ProviderError, match="malformed"):
        _parse_tool_arguments("{not json")
    with pytest.raises(ProviderError, match="JSON object"):
        _parse_tool_arguments("[1, 2]")


def test_wire_tool_name_round_trip() -> None:
    assert wire_tool_name("files.move") == "files__move"
    assert unwire_tool_name("files__move") == "files.move"
    assert unwire_tool_name(wire_tool_name("calculator")) == "calculator"


def test_openai_message_translation() -> None:
    out = to_openai_messages(_conversation_with_tools())
    assert out[0] == {"role": "system", "content": "You are Jarvis."}
    assert out[1] == {"role": "user", "content": "Move the file."}

    assistant = out[2]
    assert assistant["role"] == "assistant"
    call = assistant["tool_calls"][0]
    assert call["function"]["name"] == "files__move"
    assert call["function"]["arguments"] == '{"src": "a", "dst": "b"}'

    assert out[3] == {"role": "tool", "tool_call_id": "tc1", "content": "moved"}
    assert out[4]["tool_call_id"] == "tc2"


def test_openai_tools_translation() -> None:
    tools = [
        ToolSpec(name="files.move", description="Move a file"),
        ToolSpec(
            name="web.search",
            description="Search",
            parameters_schema={
                "type": "object",
                "properties": {"q": {"type": "string"}},
            },
        ),
    ]
    out = to_openai_tools(tools)
    assert out[0]["function"]["name"] == "files__move"
    assert out[0]["function"]["parameters"] == {"type": "object", "properties": {}}
    assert out[1]["function"]["parameters"]["properties"]["q"] == {"type": "string"}


def test_anthropic_split_system_joins_all_system_messages() -> None:
    messages = [
        ChatMessage(role=Role.SYSTEM, content="Part one."),
        ChatMessage(role=Role.USER, content="hi"),
        ChatMessage(role=Role.SYSTEM, content="Part two."),
    ]
    system, rest = split_system(messages)
    assert system == "Part one.\n\nPart two."
    assert [m.role for m in rest] == [Role.USER]


def test_anthropic_merges_consecutive_tool_results_into_one_user_turn() -> None:
    out = to_anthropic_messages(_conversation_with_tools())
    assistant = out[1]  # system removed; [user, assistant, user(tool results)]
    assert assistant["role"] == "assistant"
    tool_use = assistant["content"][0]
    assert tool_use["type"] == "tool_use"
    assert tool_use["name"] == "files__move"
    assert tool_use["input"] == {"src": "a", "dst": "b"}

    results_turn = out[2]
    assert results_turn["role"] == "user"
    assert [b["type"] for b in results_turn["content"]] == [
        "tool_result",
        "tool_result",
    ]
    assert results_turn["content"][0]["tool_use_id"] == "tc1"
    assert results_turn["content"][1]["tool_use_id"] == "tc2"
    assert len(out) == 3  # both results merged, not two user turns


def test_gemini_contents_translation_resolves_tool_names_from_history() -> None:
    contents = to_gemini_contents(_conversation_with_tools())
    # system is skipped: [user, model(function_calls), user(fr), user(fr)]
    assert contents[0].role == "user"
    assert contents[1].role == "model"
    function_call = (
        contents[1].parts[1].function_call
    )  # parts[0] would be text if present
    assert function_call is not None

    first_response = contents[2].parts[0].function_response
    assert first_response is not None
    assert first_response.name == "files__move"  # resolved via tc1 -> files.move
    assert first_response.response == {"result": "moved"}

    second_response = contents[3].parts[0].function_response
    assert second_response is not None
    assert second_response.name == "files__list"


def test_gemini_assistant_parts_include_wired_call_names() -> None:
    contents = to_gemini_contents(_conversation_with_tools())
    model_parts = contents[1].parts
    names = [p.function_call.name for p in model_parts if p.function_call is not None]
    assert names == ["files__move", "files__list"]
