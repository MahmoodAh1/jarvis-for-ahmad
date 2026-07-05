"""Adapter for every OpenAI-wire-compatible provider.

One implementation covers OpenAI, Groq, OpenRouter, Ollama, and LM Studio —
they differ only in ``base_url`` and API key. Translation helpers are
module-level pure functions so they can be unit-tested without a network.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx
import openai
from openai import AsyncOpenAI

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
    "stop": FinishReason.STOP,
    "tool_calls": FinishReason.TOOL_CALLS,
    "length": FinishReason.LENGTH,
}


def to_openai_messages(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for message in messages:
        if message.role is Role.TOOL:
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": message.tool_call_id,
                    "content": message.content or "",
                }
            )
        elif message.role is Role.ASSISTANT and message.tool_calls:
            entry: dict[str, Any] = {"role": "assistant", "content": message.content}
            entry["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": wire_tool_name(tc.name),
                        "arguments": json.dumps(tc.arguments),
                    },
                }
                for tc in message.tool_calls
            ]
            out.append(entry)
        elif message.images:
            parts: list[dict[str, Any]] = [
                {"type": "text", "text": message.content or ""}
            ]
            parts.extend(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{img.mime_type};base64,{img.data}"},
                }
                for img in message.images
            )
            out.append({"role": "user", "content": parts})
        else:
            out.append({"role": message.role.value, "content": message.content or ""})
    return out


def to_openai_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": wire_tool_name(tool.name),
                "description": tool.description,
                "parameters": tool.parameters_schema
                or {"type": "object", "properties": {}},
            },
        }
        for tool in tools
    ]


def _parse_tool_arguments(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProviderError(
            f"model returned malformed tool arguments: {raw!r}"
        ) from exc
    if parsed is None:
        return {}  # some models emit JSON null for no-arg tools (seen live on Groq)
    if not isinstance(parsed, dict):
        raise ProviderError(f"tool arguments must be a JSON object, got: {raw!r}")
    return parsed


@dataclass
class _ToolCallDraft:
    id: str = ""
    name: str = ""
    arguments: str = ""


@dataclass
class _StreamState:
    """Accumulates deltas until the final response can be assembled."""

    text: str = ""
    finish: FinishReason = FinishReason.OTHER
    drafts: dict[int, _ToolCallDraft] = field(default_factory=dict)
    usage: TokenUsage = field(default_factory=TokenUsage)

    def to_tool_calls(self) -> list[ToolCall]:
        return [
            ToolCall(
                id=draft.id or f"call_{index}",
                name=unwire_tool_name(draft.name),
                arguments=_parse_tool_arguments(draft.arguments),
            )
            for index, draft in sorted(self.drafts.items())
        ]


class OpenAICompatProvider(LLMProvider):
    def __init__(
        self, name: str, *, base_url: str, api_key: str | None, timeout_s: float
    ):
        super().__init__(
            name, ProviderCapabilities(tools=True, vision=False, json_mode=True)
        )
        self._client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key or "not-required",  # local endpoints ignore the key
            timeout=timeout_s,
            max_retries=0,  # retries/fallbacks are the router's job
        )

    async def complete(self, request: LLMRequest, *, model: str) -> LLMResponse:
        try:
            response = await self._client.chat.completions.create(
                **self._request_kwargs(request, model)
            )
        except (openai.OpenAIError, httpx.HTTPError, TimeoutError) as exc:
            raise ProviderError(f"{self.name}: {exc}") from exc

        choice = response.choices[0]
        raw_message = choice.message
        tool_calls = [
            ToolCall(
                id=tc.id,
                name=unwire_tool_name(tc.function.name),
                arguments=_parse_tool_arguments(tc.function.arguments),
            )
            for tc in raw_message.tool_calls or []
        ]
        usage = TokenUsage(
            input_tokens=getattr(response.usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(response.usage, "completion_tokens", 0) or 0,
        )
        return LLMResponse(
            message=ChatMessage(
                role=Role.ASSISTANT,
                content=(
                    raw_message.content if tool_calls else (raw_message.content or "")
                ),
                tool_calls=tool_calls,
            ),
            usage=usage,
            model=model,
            provider=self.name,
            finish_reason=_FINISH_MAP.get(
                choice.finish_reason or "", FinishReason.OTHER
            ),
        )

    async def stream(
        self, request: LLMRequest, *, model: str
    ) -> AsyncIterator[StreamChunk]:
        state = _StreamState()
        try:
            stream = await self._client.chat.completions.create(
                **self._request_kwargs(request, model),
                stream=True,
                stream_options={"include_usage": True},
            )
            async for chunk in stream:
                if chunk.usage is not None:
                    state.usage = TokenUsage(
                        input_tokens=chunk.usage.prompt_tokens or 0,
                        output_tokens=chunk.usage.completion_tokens or 0,
                    )
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                if choice.finish_reason:
                    state.finish = _FINISH_MAP.get(
                        choice.finish_reason, FinishReason.OTHER
                    )
                delta = choice.delta
                if delta is None:
                    continue
                if delta.content:
                    state.text += delta.content
                    yield StreamChunk(delta=delta.content)
                for tc in delta.tool_calls or []:
                    draft = state.drafts.setdefault(tc.index, _ToolCallDraft())
                    if tc.id:
                        draft.id = tc.id
                    if tc.function and tc.function.name:
                        draft.name += tc.function.name
                    if tc.function and tc.function.arguments:
                        draft.arguments += tc.function.arguments
        except (openai.OpenAIError, httpx.HTTPError, TimeoutError) as exc:
            raise ProviderError(f"{self.name}: {exc}") from exc

        tool_calls = state.to_tool_calls()
        yield StreamChunk(
            response=LLMResponse(
                message=ChatMessage(
                    role=Role.ASSISTANT,
                    content=state.text if (state.text or not tool_calls) else None,
                    tool_calls=tool_calls,
                ),
                usage=state.usage,
                model=model,
                provider=self.name,
                finish_reason=state.finish,
            )
        )

    async def close(self) -> None:
        await self._client.close()

    def _request_kwargs(self, request: LLMRequest, model: str) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": to_openai_messages(request.messages),
            "max_tokens": request.max_tokens,
        }
        if request.temperature is not None:
            kwargs["temperature"] = request.temperature
        if request.tools:
            kwargs["tools"] = to_openai_tools(request.tools)
        if request.json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        return kwargs
