"""Router: role resolution, fallback chains, streaming semantics, usage."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from assistant.config.settings import (
    LLMSettings,
    ProviderSettings,
    RoleSettings,
    RolesSettings,
)
from assistant.core.errors import (
    AllProvidersFailedError,
    ProviderError,
    ProviderNotConfiguredError,
)
from assistant.llm.base import (
    FinishReason,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderCapabilities,
    StreamChunk,
)
from assistant.llm.router import ModelRouter
from assistant.llm.usage import UsageTracker
from assistant.models.messages import ChatMessage, Role, TokenUsage


def _settings() -> LLMSettings:
    return LLMSettings(
        roles=RolesSettings(
            chat=RoleSettings(
                provider="primary", model="model-a", fallbacks=["backup/model-b"]
            ),
            fast=RoleSettings(provider="primary", model="model-a"),
            vision=RoleSettings(provider="primary", model="model-a"),
        ),
        providers={
            "primary": ProviderSettings(
                kind="openai_compat", base_url="http://localhost:1"
            ),
            "backup": ProviderSettings(
                kind="openai_compat", base_url="http://localhost:2"
            ),
        },
    )


class FakeProvider(LLMProvider):
    def __init__(
        self,
        name: str,
        *,
        error: Exception | None = None,
        fail_mid_stream: bool = False,
    ) -> None:
        super().__init__(name, ProviderCapabilities())
        self._error = error
        self._fail_mid_stream = fail_mid_stream
        self.calls = 0

    def _response(self, model: str) -> LLMResponse:
        return LLMResponse(
            message=ChatMessage(role=Role.ASSISTANT, content="hello world"),
            usage=TokenUsage(input_tokens=10, output_tokens=5),
            model=model,
            provider=self.name,
            finish_reason=FinishReason.STOP,
        )

    async def complete(self, request: LLMRequest, *, model: str) -> LLMResponse:
        self.calls += 1
        if self._error is not None:
            raise self._error
        return self._response(model)

    async def stream(
        self, request: LLMRequest, *, model: str
    ) -> AsyncIterator[StreamChunk]:
        self.calls += 1
        if self._error is not None and not self._fail_mid_stream:
            raise self._error
        yield StreamChunk(delta="hello ")
        if self._error is not None:
            raise self._error
        yield StreamChunk(delta="world")
        yield StreamChunk(response=self._response(model))


class FakeRegistry:
    def __init__(
        self, providers: dict[str, LLMProvider], missing: set[str] | None = None
    ):
        self._providers = providers
        self._missing = missing or set()

    def get(self, name: str) -> LLMProvider:
        if name in self._missing:
            raise ProviderNotConfiguredError(f"provider {name!r} needs A_KEY")
        return self._providers[name]


def _request() -> LLMRequest:
    return LLMRequest(messages=[ChatMessage(role=Role.USER, content="hi")])


@pytest.fixture
def usage(tmp_path: Path) -> UsageTracker:
    return UsageTracker(tmp_path)


async def test_primary_provider_used(usage: UsageTracker) -> None:
    primary = FakeProvider("primary")
    registry = FakeRegistry({"primary": primary})
    router = ModelRouter(_settings(), registry, usage)  # type: ignore[arg-type]
    response = await router.complete("chat", _request())
    assert response.provider == "primary"
    assert response.model == "model-a"
    assert usage.today().calls == 1


async def test_provider_error_falls_back(usage: UsageTracker) -> None:
    primary = FakeProvider("primary", error=ProviderError("primary: 500"))
    backup = FakeProvider("backup")
    registry = FakeRegistry({"primary": primary, "backup": backup})
    router = ModelRouter(_settings(), registry, usage)  # type: ignore[arg-type]
    response = await router.complete("chat", _request())
    assert response.provider == "backup"
    assert response.model == "model-b"
    assert primary.calls == 1


async def test_missing_api_key_falls_back(usage: UsageTracker) -> None:
    backup = FakeProvider("backup")
    registry = FakeRegistry({"backup": backup}, missing={"primary"})
    router = ModelRouter(_settings(), registry, usage)  # type: ignore[arg-type]
    response = await router.complete("chat", _request())
    assert response.provider == "backup"


async def test_all_failed_reports_every_candidate(usage: UsageTracker) -> None:
    registry = FakeRegistry({}, missing={"primary", "backup"})
    router = ModelRouter(_settings(), registry, usage)  # type: ignore[arg-type]
    with pytest.raises(
        AllProvidersFailedError, match=r"primary/model-a.*backup/model-b"
    ):
        await router.complete("chat", _request())


async def test_stream_falls_back_before_first_chunk(usage: UsageTracker) -> None:
    primary = FakeProvider("primary", error=ProviderError("boom"))
    backup = FakeProvider("backup")
    registry = FakeRegistry({"primary": primary, "backup": backup})
    router = ModelRouter(_settings(), registry, usage)  # type: ignore[arg-type]

    text = ""
    final = None
    async for chunk in router.stream("chat", _request()):
        text += chunk.delta
        if chunk.response is not None:
            final = chunk.response
    assert text == "hello world"
    assert final is not None and final.provider == "backup"
    assert usage.today().calls == 1


async def test_stream_does_not_fall_back_mid_stream(usage: UsageTracker) -> None:
    primary = FakeProvider("primary", error=ProviderError("boom"), fail_mid_stream=True)
    backup = FakeProvider("backup")
    registry = FakeRegistry({"primary": primary, "backup": backup})
    router = ModelRouter(_settings(), registry, usage)  # type: ignore[arg-type]

    received: list[str] = []
    with pytest.raises(ProviderError):
        async for chunk in router.stream("chat", _request()):
            received.append(chunk.delta)
    assert received == ["hello "]  # partial output surfaced, then the error
    assert backup.calls == 0  # no silent answer-splicing


async def test_fast_role_has_no_fallbacks(usage: UsageTracker) -> None:
    registry = FakeRegistry(
        {"primary": FakeProvider("primary", error=ProviderError("x"))}
    )
    router = ModelRouter(_settings(), registry, usage)  # type: ignore[arg-type]
    with pytest.raises(AllProvidersFailedError):
        await router.complete("fast", _request())
