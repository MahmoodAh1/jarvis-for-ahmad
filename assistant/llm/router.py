"""Role-based model routing with fallback chains (ARCHITECTURE.md §10).

Callers ask for a *role* (``chat`` / ``fast`` / ``vision``), never a concrete
model. The router tries the role's primary provider, then each configured
fallback, treating provider errors and missing API keys as fallback triggers.
Streaming falls back only if the failure happens before the first token —
once output has flowed to the caller, a silent mid-stream provider switch
would splice two different answers together.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from loguru import logger

from assistant.config.settings import LLMSettings, RoleSettings
from assistant.core.errors import (
    AllProvidersFailedError,
    ProviderError,
    ProviderNotConfiguredError,
)
from assistant.llm.base import LLMRequest, LLMResponse, RoleName, StreamChunk
from assistant.llm.registry import ProviderRegistry
from assistant.llm.usage import UsageTracker


class ModelRouter:
    def __init__(
        self,
        settings: LLMSettings,
        registry: ProviderRegistry,
        usage: UsageTracker,
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._usage = usage
        self._ceiling_warned = False

    async def complete(self, role: RoleName, request: LLMRequest) -> LLMResponse:
        failures: list[str] = []
        for provider_name, model in self._candidates(role):
            try:
                provider = self._registry.get(provider_name)
                response = await provider.complete(request, model=model)
            except (ProviderError, ProviderNotConfiguredError) as exc:
                logger.warning("LLM {}/{} failed: {}", provider_name, model, exc)
                failures.append(f"{provider_name}/{model}: {exc}")
                continue
            self._record(role, response)
            return response
        raise AllProvidersFailedError(
            f"role {role!r}: all candidates failed — " + " | ".join(failures)
        )

    async def stream(
        self, role: RoleName, request: LLMRequest
    ) -> AsyncIterator[StreamChunk]:
        failures: list[str] = []
        for provider_name, model in self._candidates(role):
            started = False
            try:
                provider = self._registry.get(provider_name)
                async for chunk in provider.stream(request, model=model):
                    started = True
                    if chunk.response is not None:
                        self._record(role, chunk.response)
                    yield chunk
                return
            except (ProviderError, ProviderNotConfiguredError) as exc:
                if started:
                    # Output already reached the caller; a silent provider
                    # switch here would splice two answers together.
                    raise
                logger.warning(
                    "LLM {}/{} failed to start: {}", provider_name, model, exc
                )
                failures.append(f"{provider_name}/{model}: {exc}")
        raise AllProvidersFailedError(
            f"role {role!r}: all candidates failed — " + " | ".join(failures)
        )

    def _candidates(self, role: RoleName) -> list[tuple[str, str]]:
        role_settings: RoleSettings = getattr(self._settings.roles, role)
        candidates = [(role_settings.provider, role_settings.model)]
        for ref in role_settings.fallbacks:
            provider_name, model = ref.split("/", 1)
            candidates.append((provider_name, model))
        return candidates

    def _record(self, role: RoleName, response: LLMResponse) -> None:
        self._usage.record(response.provider, response.model, role, response.usage)
        today = self._usage.today()
        ceiling = self._settings.cost_ceiling_per_day_usd
        if today.cost_usd > ceiling and not self._ceiling_warned:
            self._ceiling_warned = True
            logger.warning(
                "Daily LLM cost ${:.2f} exceeded the ${:.2f} ceiling — "
                "consider switching roles to a local provider",
                today.cost_usd,
                ceiling,
            )
