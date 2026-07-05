"""The frozen public API a plugin may import.

Plugins import *only* from ``assistant.plugins.sdk`` — never from other
``assistant.*`` internals. Keeping the surface small and stable here lets the
rest of the codebase evolve without breaking third-party plugins.
"""

from __future__ import annotations

from assistant.core.errors import PermissionDeniedError, PluginError
from assistant.models.events import Event, EventPriority
from assistant.models.tools import PermissionTier, ToolSpec
from assistant.plugins.base import BasePlugin
from assistant.plugins.context import PluginContext

__all__ = [
    "BasePlugin",
    "Event",
    "EventPriority",
    "PermissionDeniedError",
    "PermissionTier",
    "PluginContext",
    "PluginError",
    "ToolSpec",
]
