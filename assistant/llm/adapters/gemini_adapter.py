"""Google Gemini adapter (google-genai SDK).

Gemini function calls carry no ids, so this adapter synthesizes them for our
unified format and rebuilds the id->name mapping from conversation history
when translating tool results back (``FunctionResponse`` wants the name).
"""

from __future__ import annotations

import base64
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as gtypes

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


def to_gemini_contents(messages: list[ChatMessage]) -> list[gtypes.Content]:
    id_to_name: dict[str, str] = {}
    contents: list[gtypes.Content] = []
    for message in messages:
        if message.role is Role.SYSTEM:
            continue  # goes into system_instruction
        if message.role is Role.ASSISTANT:
            parts: list[gtypes.Part] = []
            if message.content:
                parts.append(gtypes.Part(text=message.content))
            for tc in message.tool_calls:
                id_to_name[tc.id] = tc.name
                parts.append(
                    gtypes.Part(
                        function_call=gtypes.FunctionCall(
                            name=wire_tool_name(tc.name), args=tc.arguments
                        )
                    )
                )
            contents.append(
                gtypes.Content(role="model", parts=parts or [gtypes.Part(text="")])
            )
        elif message.role is Role.TOOL:
            name = id_to_name.get(message.tool_call_id or "", "unknown_tool")
            contents.append(
                gtypes.Content(
                    role="user",
                    parts=[
                        gtypes.Part(
                            function_response=gtypes.FunctionResponse(
                                name=wire_tool_name(name),
                                response={"result": message.content or ""},
                            )
                        )
                    ],
                )
            )
        else:
            parts = [gtypes.Part(text=message.content or "")]
            for image in message.images:
                parts.append(
                    gtypes.Part.from_bytes(
                        data=base64.b64decode(image.data), mime_type=image.mime_type
                    )
                )
            contents.append(gtypes.Content(role="user", parts=parts))
    return contents


def _to_gemini_tools(tools: list[ToolSpec]) -> list[gtypes.Tool]:
    declarations = [
        gtypes.FunctionDeclaration(
            name=wire_tool_name(tool.name),
            description=tool.description,
            parameters_json_schema=tool.parameters_schema
            or {"type": "object", "properties": {}},
        )
        for tool in tools
    ]
    return [gtypes.Tool(function_declarations=declarations)]


class GeminiProvider(LLMProvider):
    def __init__(self, name: str, *, api_key: str, timeout_s: float):
        super().__init__(
            name, ProviderCapabilities(tools=True, vision=True, json_mode=True)
        )
        self._client = genai.Client(
            api_key=api_key,
            http_options=gtypes.HttpOptions(timeout=int(timeout_s * 1000)),
        )

    async def complete(self, request: LLMRequest, *, model: str) -> LLMResponse:
        try:
            response = await self._client.aio.models.generate_content(
                model=model,
                contents=to_gemini_contents(request.messages),
                config=self._config(request),
            )
        except genai_errors.APIError as exc:
            raise ProviderError(f"{self.name}: {exc}") from exc
        return self._to_response(response, model)

    async def stream(
        self, request: LLMRequest, *, model: str
    ) -> AsyncIterator[StreamChunk]:
        text = ""
        tool_calls: list[ToolCall] = []
        usage = TokenUsage()
        finish = FinishReason.OTHER
        try:
            stream = await self._client.aio.models.generate_content_stream(
                model=model,
                contents=to_gemini_contents(request.messages),
                config=self._config(request),
            )
            async for chunk in stream:
                if chunk.usage_metadata is not None:
                    usage = _usage_from_metadata(chunk.usage_metadata)
                if not chunk.candidates:
                    continue
                candidate = chunk.candidates[0]
                if candidate.finish_reason is not None:
                    finish = _map_finish(str(candidate.finish_reason))
                if candidate.content is None:
                    continue
                for part in candidate.content.parts or []:
                    if part.text:
                        text += part.text
                        yield StreamChunk(delta=part.text)
                    elif part.function_call is not None:
                        tool_calls.append(_to_tool_call(part.function_call))
        except genai_errors.APIError as exc:
            raise ProviderError(f"{self.name}: {exc}") from exc

        if tool_calls:
            finish = FinishReason.TOOL_CALLS
        yield StreamChunk(
            response=LLMResponse(
                message=ChatMessage(
                    role=Role.ASSISTANT,
                    content=text if (text or not tool_calls) else None,
                    tool_calls=tool_calls,
                ),
                usage=usage,
                model=model,
                provider=self.name,
                finish_reason=finish,
            )
        )

    def _config(self, request: LLMRequest) -> gtypes.GenerateContentConfig:
        system_parts = [
            m.content for m in request.messages if m.role is Role.SYSTEM and m.content
        ]
        config = gtypes.GenerateContentConfig(
            max_output_tokens=request.max_tokens,
            system_instruction="\n\n".join(system_parts) or None,
        )
        if request.temperature is not None:
            config.temperature = request.temperature
        if request.tools:
            config.tools = _to_gemini_tools(request.tools)
        if request.json_mode:
            config.response_mime_type = "application/json"
        return config

    def _to_response(self, response: Any, model: str) -> LLMResponse:
        if not response.candidates:
            raise ProviderError(f"{self.name}: no candidates returned (safety block?)")
        candidate = response.candidates[0]
        text = ""
        tool_calls: list[ToolCall] = []
        if candidate.content is not None:
            for part in candidate.content.parts or []:
                if part.text:
                    text += part.text
                elif part.function_call is not None:
                    tool_calls.append(_to_tool_call(part.function_call))
        finish = (
            FinishReason.TOOL_CALLS
            if tool_calls
            else _map_finish(str(candidate.finish_reason))
        )
        usage = TokenUsage()
        if response.usage_metadata is not None:
            usage = _usage_from_metadata(response.usage_metadata)
        return LLMResponse(
            message=ChatMessage(
                role=Role.ASSISTANT,
                content=text if (text or not tool_calls) else None,
                tool_calls=tool_calls,
            ),
            usage=usage,
            model=model,
            provider=self.name,
            finish_reason=finish,
        )


def _to_tool_call(function_call: gtypes.FunctionCall) -> ToolCall:
    return ToolCall(
        id=f"call_{uuid4().hex[:12]}",
        name=unwire_tool_name(function_call.name or "unknown_tool"),
        arguments=dict(function_call.args or {}),
    )


def _usage_from_metadata(metadata: Any) -> TokenUsage:
    return TokenUsage(
        input_tokens=metadata.prompt_token_count or 0,
        output_tokens=metadata.candidates_token_count or 0,
    )


def _map_finish(reason: str) -> FinishReason:
    if reason.endswith("STOP"):
        return FinishReason.STOP
    if reason.endswith("MAX_TOKENS"):
        return FinishReason.LENGTH
    return FinishReason.OTHER
