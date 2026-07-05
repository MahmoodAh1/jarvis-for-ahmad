"""PluginContext — the only capability surface a plugin receives.

A plugin never imports assistant internals; everything it may do is reachable
through this object: register tools, use a topic-scoped bus, read its config,
check granted permission scopes, and log under its own name. Tools registered
here are tracked so the manager can cleanly unregister them on stop.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from loguru import logger as _root_logger

from assistant.core.errors import PermissionDeniedError, PluginError
from assistant.core.events.bus import EventBus, Subscription
from assistant.models.events import Event
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolHandler, ToolRegistry


class PluginContext:
    def __init__(
        self,
        name: str,
        bus: EventBus,
        tools: ToolRegistry,
        config: dict[str, Any],
        granted: set[str],
    ) -> None:
        self._name = name
        self._bus = bus
        self._tools = tools
        self._config = config
        self._granted = granted
        self._registered_tools: list[str] = []
        self._subscriptions: list[Subscription] = []
        self.logger = _root_logger.bind(plugin=name)

    @property
    def name(self) -> str:
        return self._name

    @property
    def config(self) -> dict[str, Any]:
        return dict(self._config)

    # -- permissions ----------------------------------------------------------

    def granted(self, scope: str) -> bool:
        return scope in self._granted

    def require(self, scope: str) -> None:
        if scope not in self._granted:
            raise PermissionDeniedError(
                f"plugin {self._name!r} needs the {scope!r} permission "
                "(declare it in plugin.yaml and grant it in config)"
            )

    # -- tools ----------------------------------------------------------------

    def register_tool(self, spec: ToolSpec, handler: ToolHandler) -> None:
        # Namespacing keeps plugin tools from colliding with core tools and
        # makes their origin obvious to the model and in the audit log.
        if not spec.name.startswith(f"{self._name}."):
            raise PluginError(
                f"plugin {self._name!r} tool {spec.name!r} must be named "
                f"'{self._name}.<something>'"
            )
        self._tools.register(spec, handler)
        self._registered_tools.append(spec.name)

    # -- scoped bus -----------------------------------------------------------

    def subscribe(
        self, sub_pattern: str, handler: Callable[[Event], Awaitable[None]]
    ) -> None:
        self._subscriptions.append(
            self._bus.subscribe(sub_pattern, handler, name=f"plugin:{self._name}")
        )

    async def publish(self, event: Event) -> None:
        await self._bus.publish(event)

    # -- teardown (manager-only) ----------------------------------------------

    def _teardown(self) -> None:
        for tool_name in self._registered_tools:
            self._tools.unregister(tool_name)
        for subscription in self._subscriptions:
            self._bus.unsubscribe(subscription)
        self._registered_tools.clear()
        self._subscriptions.clear()
