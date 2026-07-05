"""Anthropic (Claude) adapter.

System messages are extracted into the ``system`` parameter with prompt
caching enabled — the large stable system prompt is the dominant repeated
token cost, so caching it pays off on every turn. Tool results are grouped
into user-turn ``tool_result`` blocks as the Messages API requires.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import anthropic
import httpx
from anthropic import AsyncAnthropic

from assistant.core.errors import ProviderError
from assistant.llm.base import (
    FinishReason,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderCapabilities,
    StreamChunk,
    unwire_tool_name,
    wire_tool_name,
)
from assistant.models.messages import ChatMessage, Role, TokenUsage, ToolCall
from assistant.models.tools import ToolSpec

_FINISH_MAP = {
    "end_turn": FinishReason.STOP,
    "stop_sequence": FinishReason.STOP,
    "tool_use": FinishReason.TOOL_CALLS,
    "max_tokens": FinishReason.LENGTH,
}


def split_system(messages: list[ChatMessage]) -> tuple[str | None, list[ChatMessage]]:
    """Collect all system messages into one string; return the rest unchanged."""
    system_parts = [m.content for m in messages if m.role is Role.SYSTEM and m.content]
    rest = [m for m in messages if m.role is not Role.SYSTEM]
    return ("\n\n".join(system_parts) or None), rest


def to_anthropic_messages(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for message in messages:
        if message.role is Role.SYSTEM:
            continue  # handled by split_system
        if message.role is Role.TOOL:
            block = {
                "type": "tool_result",
                "tool_use_id": message.tool_call_id,
                "content": message.content or "",
            }
            # Consecutive tool results must share one user turn.
            if (
                out
                and out[-1]["role"] == "user"
                and isinstance(out[-1]["content"], list)
            ):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        elif message.role is Role.ASSISTANT and message.tool_calls:
            content: list[dict[str, Any]] = []
            if message.content:
                content.append({"type": "text", "text": message.content})
            content.extend(
                {
                    "type": "tool_use",
                    "id": tc.id,
                    "name": wire_tool_name(tc.name),
                    "input": tc.arguments,
                }
                for tc in message.tool_calls
            )
            out.append({"role": "assistant", "content": content})
        elif message.images:
            blocks: list[dict[str, Any]] = [
                {"type": "text", "text": message.content or ""}
            ]
            blocks.extend(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": img.mime_type,
                        "data": img.data,
                    },
                }
                for img in message.images
            )
            out.append({"role": "user", "content": blocks})
        else:
            out.append({"role": message.role.value, "content": message.content or ""})
    return out


def to_anthropic_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "name": wire_tool_name(tool.name),
            "description": tool.description,
            "input_schema": tool.parameters_schema
            or {"type": "object", "properties": {}},
        }
        for tool in tools
    ]


class AnthropicProvider(LLMProvider):
    def __init__(self, name: str, *, api_key: str, timeout_s: float):
        super().__init__(
            name, ProviderCapabilities(tools=True, vision=True, json_mode=False)
        )
        self._client = AsyncAnthropic(api_key=api_key, timeout=timeout_s, max_retries=0)

    async def complete(self, request: LLMRequest, *, model: str) -> LLMResponse:
        try:
            response = await self._client.messages.create(
                **self._request_kwargs(request, model)
            )
        except (anthropic.AnthropicError, httpx.HTTPError, TimeoutError) as exc:
            raise ProviderError(f"{self.name}: {exc}") from exc
        return self._to_response(response, model)

    async def stream(
        self, request: LLMRequest, *, model: str
    ) -> AsyncIterator[StreamChunk]:
        try:
            async with self._client.messages.stream(
                **self._request_kwargs(request, model)
            ) as stream:
                async for text in stream.text_stream:
                    yield StreamChunk(delta=text)
                final = await stream.get_final_message()
        except (anthropic.AnthropicError, httpx.HTTPError, TimeoutError) as exc:
            raise ProviderError(f"{self.name}: {exc}") from exc
        yield StreamChunk(response=self._to_response(final, model))

    async def close(self) -> None:
        await self._client.close()

    def _request_kwargs(self, request: LLMRequest, model: str) -> dict[str, Any]:
        system, rest = split_system(request.messages)
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": to_anthropic_messages(rest),
            "max_tokens": request.max_tokens,
        }
        if system:
            kwargs["system"] = [
                {
                    "type": "text",
                    "text": system,
                    "cache_control": {"type": "ephemeral"},
                }
            ]
        if request.temperature is not None:
            kwargs["temperature"] = request.temperature
        if request.tools:
            kwargs["tools"] = to_anthropic_tools(request.tools)
        # json_mode: Anthropic has no native JSON mode; the structured-output
        # layer embeds the schema in the prompt and validates instead.
        return kwargs

    def _to_response(self, response: Any, model: str) -> LLMResponse:
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=block.id,
                        name=unwire_tool_name(block.name),
                        arguments=dict(block.input or {}),
                    )
                )
        text = "".join(text_parts)
        usage = TokenUsage(
            input_tokens=(response.usage.input_tokens or 0)
            + (getattr(response.usage, "cache_read_input_tokens", 0) or 0)
            + (getattr(response.usage, "cache_creation_input_tokens", 0) or 0),
            output_tokens=response.usage.output_tokens or 0,
        )
        return LLMResponse(
            message=ChatMessage(
                role=Role.ASSISTANT,
                content=text if (text or not tool_calls) else None,
                tool_calls=tool_calls,
            ),
            usage=usage,
            model=model,
            provider=self.name,
            finish_reason=_FINISH_MAP.get(
                response.stop_reason or "", FinishReason.OTHER
            ),
        )
