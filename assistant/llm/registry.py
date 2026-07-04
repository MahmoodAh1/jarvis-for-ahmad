"""Builds and caches provider adapters from configuration.

Providers are constructed lazily: a missing API key only fails when a role
actually tries to use that provider, and the router treats that as a normal
fallback trigger rather than a boot failure.
"""

from __future__ import annotations

from loguru import logger

from assistant.config.settings import LLMSettings, ProviderSettings
from assistant.core.errors import LLMError, ProviderNotConfiguredError
from assistant.llm.adapters.anthropic_adapter import AnthropicProvider
from assistant.llm.adapters.gemini_adapter import GeminiProvider
from assistant.llm.adapters.openai_compat import OpenAICompatProvider
from assistant.llm.base import LLMProvider
from assistant.security.vault import SecretVault


class ProviderRegistry:
    def __init__(
        self, settings: LLMSettings, secrets: SecretVault | None = None
    ) -> None:
        self._settings = settings
        self._secrets = secrets or SecretVault()
        self._providers: dict[str, LLMProvider] = {}

    def get(self, name: str) -> LLMProvider:
        if name in self._providers:
            return self._providers[name]
        config = self._settings.providers.get(name)
        if config is None:
            known = ", ".join(sorted(self._settings.providers))
            raise LLMError(f"unknown provider {name!r} (configured: {known})")
        provider = self._build(name, config)
        self._providers[name] = provider
        logger.debug("Initialized LLM provider {!r} ({})", name, config.kind)
        return provider

    async def close_all(self) -> None:
        for provider in self._providers.values():
            await provider.close()
        self._providers.clear()

    def _build(self, name: str, config: ProviderSettings) -> LLMProvider:
        api_key: str | None = None
        if config.api_key_env:
            api_key = self._secrets.get(config.api_key_env)
            if api_key is None:
                raise ProviderNotConfiguredError(
                    f"provider {name!r} needs {config.api_key_env} — "
                    "store it with 'jarvis --set-secret' or add it to .env"
                )
        timeout_s = self._settings.request_timeout_s
        if config.kind == "openai_compat":
            assert config.base_url is not None  # enforced by settings validation
            return OpenAICompatProvider(
                name, base_url=config.base_url, api_key=api_key, timeout_s=timeout_s
            )
        if config.kind == "anthropic":
            assert api_key is not None
            return AnthropicProvider(name, api_key=api_key, timeout_s=timeout_s)
        if config.kind == "gemini":
            assert api_key is not None
            return GeminiProvider(name, api_key=api_key, timeout_s=timeout_s)
        raise LLMError(f"provider {name!r} has unsupported kind {config.kind!r}")
