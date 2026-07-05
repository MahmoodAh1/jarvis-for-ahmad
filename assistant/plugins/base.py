"""BasePlugin — the lifecycle contract every plugin implements.

``setup`` receives the PluginContext and is where tools/subscriptions are
registered. ``start``/``stop`` are for background work (default no-ops).
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from assistant.plugins.context import PluginContext


class BasePlugin(ABC):
    @abstractmethod
    async def setup(self, ctx: PluginContext) -> None:
        """Register tools, subscriptions, and initialize using ``ctx``."""

    async def start(self) -> None:  # noqa: B027 - optional hook, intentionally no-op
        """Begin any background work. Called after setup succeeds."""

    async def stop(self) -> None:  # noqa: B027 - optional hook, intentionally no-op
        """Release resources. Called in reverse load order on shutdown."""
