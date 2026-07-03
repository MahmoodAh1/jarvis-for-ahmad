"""Tool metadata models: how capabilities are described to the LLM and gated.

The runtime ``Tool`` (spec + handler) lives with the tool framework; this
module holds the pure-data part shared across layers.
"""

from __future__ import annotations

import re
from enum import IntEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TOOL_NAME_PATTERN = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")


class PermissionTier(IntEnum):
    SAFE = 0  # read-only: search, screenshot, look up
    LOW = 1  # benign actions: open an app, read clipboard
    MEDIUM = 2  # state changes: write/move files, keyboard/mouse, shell reads
    HIGH = 3  # destructive/irreversible: delete, shell writes, power actions


class ToolSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = Field(min_length=1)
    parameters_schema: dict[str, Any] = Field(default_factory=dict)  # JSON Schema
    tier: PermissionTier = PermissionTier.SAFE
    requires_confirmation: bool = False

    @field_validator("name")
    @classmethod
    def _name_shape(cls, value: str) -> str:
        if not TOOL_NAME_PATTERN.match(value):
            raise ValueError(
                f"invalid tool name {value!r}: lowercase dotted segments only"
            )
        return value

    @model_validator(mode="after")
    def _high_tier_always_confirms(self) -> Self:
        # Rejected rather than silently corrected: a HIGH tool declared without
        # confirmation is an author error worth surfacing, not patching over.
        if self.tier is PermissionTier.HIGH and not self.requires_confirmation:
            raise ValueError("HIGH-tier tools must set requires_confirmation=True")
        return self
