"""Provider-independent LLM interface (ARCHITECTURE.md §10).

Adapters translate the unified request/response types to each provider's wire
format. Streaming yields text deltas as they arrive; the final chunk carries
the complete ``LLMResponse`` (message with tool calls, usage, finish reason).
Tool names are dotted internally (``files.move``) but most providers restrict
function names to ``[a-zA-Z0-9_-]``, so adapters use ``wire_tool_name`` /
``unwire_tool_name`` at the boundary.

Image/vision content parts are added to ``ChatMessage`` in the vision
milestone; until then requests are text-only.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from assistant.models.messages import ChatMessage, TokenUsage
from assistant.models.tools import ToolSpec

RoleName = Literal["chat", "fast", "vision"]


def wire_tool_name(name: str) -> str:
    """``files.move`` -> ``files__move`` (provider-safe function name)."""
    return name.replace(".", "__")


def unwire_tool_name(name: str) -> str:
    """``files__move`` -> ``files.move``."""
    return name.replace("__", ".")


class ProviderCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True)

    tools: bool = True
    vision: bool = False
    json_mode: bool = False  # provider-native JSON output mode


class LLMRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1)
    tools: list[ToolSpec] = Field(default_factory=list)
    temperature: float | None = None
    max_tokens: int = Field(default=2048, ge=1)
    json_mode: bool = False


class FinishReason(StrEnum):
    STOP = "stop"
    TOOL_CALLS = "tool_calls"
    LENGTH = "length"
    OTHER = "other"


class LLMResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: ChatMessage
    usage: TokenUsage
    model: str
    provider: str
    finish_reason: FinishReason


class StreamChunk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delta: str = ""
    response: LLMResponse | None = None  # set on the final chunk only


class LLMProvider(ABC):
    """One configured provider endpoint (e.g. 'groq', 'ollama')."""

    def __init__(self, name: str, capabilities: ProviderCapabilities) -> None:
        self.name = name
        self.capabilities = capabilities

    @abstractmethod
    async def complete(self, request: LLMRequest, *, model: str) -> LLMResponse: ...

    @abstractmethod
    def stream(
        self, request: LLMRequest, *, model: str
    ) -> AsyncIterator[StreamChunk]: ...

    async def close(self) -> None:  # noqa: B027  (optional hook, default no-op)
        """Release underlying HTTP resources."""
