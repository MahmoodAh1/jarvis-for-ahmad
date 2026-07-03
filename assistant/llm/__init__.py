"""Provider-independent LLM layer: adapters, role router, structured output, usage."""

from assistant.llm.base import (
    FinishReason,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderCapabilities,
    RoleName,
    StreamChunk,
)
from assistant.llm.registry import ProviderRegistry
from assistant.llm.router import ModelRouter
from assistant.llm.structured import generate_structured
from assistant.llm.usage import UsageTracker

__all__ = [
    "FinishReason",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "ModelRouter",
    "ProviderCapabilities",
    "ProviderRegistry",
    "RoleName",
    "StreamChunk",
    "UsageTracker",
    "generate_structured",
]
