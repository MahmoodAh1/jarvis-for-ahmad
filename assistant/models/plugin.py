"""Plugin manifest and lifecycle-state models (ARCHITECTURE.md §9)."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

PLUGIN_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{1,40}$")
VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:[-+.][0-9A-Za-z.-]+)?$")
SCOPE_PATTERN = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")


class PluginState(StrEnum):
    DISCOVERED = "discovered"
    LOADED = "loaded"
    RUNNING = "running"
    STOPPED = "stopped"
    FAILED = "failed"  # isolated: a failed plugin never blocks boot


class PluginManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    version: str
    description: str = Field(min_length=1)
    author: str = "unknown"
    requires_core: str = ">=0.1"
    permissions: list[str] = Field(default_factory=list)
    settings_schema: dict[str, Any] | None = None

    @field_validator("name")
    @classmethod
    def _name_shape(cls, value: str) -> str:
        if not PLUGIN_NAME_PATTERN.match(value):
            raise ValueError(f"invalid plugin name {value!r}")
        return value

    @field_validator("version")
    @classmethod
    def _version_shape(cls, value: str) -> str:
        if not VERSION_PATTERN.match(value):
            raise ValueError(f"invalid version {value!r}: expected semver like 1.2.3")
        return value

    @field_validator("permissions")
    @classmethod
    def _scope_shape(cls, value: list[str]) -> list[str]:
        for scope in value:
            if not SCOPE_PATTERN.match(scope):
                raise ValueError(f"invalid permission scope {scope!r}")
        return value
