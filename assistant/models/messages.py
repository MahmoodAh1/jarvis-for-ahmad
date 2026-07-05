"""Chat-domain models shared by the LLM layer, brain, memory, and agents.

These form the provider-independent message format; each LLM adapter
translates them to its provider's wire format.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ImagePart(BaseModel):
    """An image attached to a message, for vision-capable models."""

    model_config = ConfigDict(extra="forbid")

    data: str  # base64-encoded image bytes
    mime_type: str = "image/png"


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    content: str
    is_error: bool = False


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def __add__(self, other: TokenUsage) -> TokenUsage:
        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cost_usd=self.cost_usd + other.cost_usd,
        )


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str | None = None
    images: list[ImagePart] = Field(default_factory=list)

    @model_validator(mode="after")
    def _shape_matches_role(self) -> Self:
        if self.role is Role.TOOL and not self.tool_call_id:
            raise ValueError("tool messages require tool_call_id")
        if self.role is not Role.TOOL and self.tool_call_id:
            raise ValueError("tool_call_id is only valid on tool messages")
        if self.role is not Role.ASSISTANT and self.tool_calls:
            raise ValueError("only assistant messages may carry tool_calls")
        if self.images and self.role is not Role.USER:
            raise ValueError("images may only be attached to user messages")
        if self.content is None and not self.tool_calls and not self.images:
            raise ValueError("a message needs content, tool_calls, or images")
        return self
