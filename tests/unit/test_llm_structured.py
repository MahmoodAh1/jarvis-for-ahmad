"""Structured output: schema injection, validation, corrective retry."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from assistant.core.errors import StructuredOutputError
from assistant.llm.base import FinishReason, LLMRequest, LLMResponse
from assistant.llm.structured import extract_json, generate_structured
from assistant.models.messages import ChatMessage, Role, TokenUsage


class Answer(BaseModel):
    city: str
    population: int


class FakeRouter:
    def __init__(self, replies: list[str]) -> None:
        self._replies = replies
        self.requests: list[LLMRequest] = []

    async def complete(self, role: str, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return LLMResponse(
            message=ChatMessage(
                role=Role.ASSISTANT, content=self._replies[len(self.requests) - 1]
            ),
            usage=TokenUsage(),
            model="fake-model",
            provider="fake",
            finish_reason=FinishReason.STOP,
        )


def _messages() -> list[ChatMessage]:
    return [ChatMessage(role=Role.USER, content="Largest city in France?")]


def test_extract_json_strips_fences_and_prose() -> None:
    assert extract_json('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert extract_json('Sure! Here you go: {"a": 1} hope that helps') == '{"a": 1}'
    with pytest.raises(ValueError, match="no JSON object"):
        extract_json("I cannot answer that.")


async def test_valid_first_attempt() -> None:
    router = FakeRouter(['{"city": "Paris", "population": 2100000}'])
    result = await generate_structured(router, "fast", _messages(), Answer)  # type: ignore[arg-type]
    assert result == Answer(city="Paris", population=2100000)
    assert len(router.requests) == 1

    request = router.requests[0]
    assert request.json_mode is True
    assert request.temperature == 0.0
    schema_message = request.messages[-1]
    assert schema_message.role is Role.SYSTEM
    assert "JSON Schema" in (schema_message.content or "")


async def test_invalid_then_corrected() -> None:
    router = FakeRouter(
        ['{"city": "Paris"}', '{"city": "Paris", "population": 2100000}']
    )
    result = await generate_structured(router, "fast", _messages(), Answer)  # type: ignore[arg-type]
    assert result.population == 2100000
    assert len(router.requests) == 2

    retry_messages = router.requests[1].messages
    assert any(
        m.role is Role.USER and "failed schema validation" in (m.content or "")
        for m in retry_messages
    )
    assert any(m.role is Role.ASSISTANT for m in retry_messages)  # bad reply included


async def test_exhausted_retries_raise() -> None:
    router = FakeRouter(["not json at all", "{}"])
    with pytest.raises(StructuredOutputError, match="Answer"):
        await generate_structured(
            router,  # type: ignore[arg-type]
            "fast",
            _messages(),
            Answer,
            max_retries=1,
        )
    assert len(router.requests) == 2
