"""PluginManager — discovers, validates, grants, and runs plugins.

Kernel component. Each plugin is loaded in isolation: a failing manifest,
version mismatch, ungranted permission, or setup/start exception marks that
one plugin FAILED and is skipped — it can never take down boot or another
plugin. Plugins stop in reverse load order, and their tools/subscriptions are
torn down through the context.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from assistant.config.settings import PluginsSettings
from assistant.core.events.bus import EventBus
from assistant.models.plugin import PluginState
from assistant.plugins.base import BasePlugin
from assistant.plugins.context import PluginContext
from assistant.plugins.discovery import DiscoveredPlugin, discover_all
from assistant.plugins.manifest import core_satisfies
from assistant.tools.registry import ToolRegistry


@dataclass
class LoadedPlugin:
    name: str
    version: str
    state: PluginState
    source: str
    detail: str = ""
    instance: BasePlugin | None = None
    context: PluginContext | None = None


class PluginManager:
    name = "plugins"

    def __init__(
        self,
        settings: PluginsSettings,
        bus: EventBus,
        tools: ToolRegistry,
        plugins_dir: Path,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._tools = tools
        self._plugins_dir = plugins_dir
        self._loaded: list[LoadedPlugin] = []

    def statuses(self) -> list[LoadedPlugin]:
        return list(self._loaded)

    async def start(self) -> None:
        if not self._settings.enabled:
            logger.info("Plugins disabled by config")
            return
        discovered = discover_all(self._plugins_dir)
        logger.info("Discovered {} plugin(s)", len(discovered))
        for plugin in discovered:
            await self._load_one(plugin)
        active = sum(1 for p in self._loaded if p.state is PluginState.RUNNING)
        logger.info("Plugins: {}/{} running", active, len(self._loaded))

    async def stop(self) -> None:
        for loaded in reversed(self._loaded):
            if loaded.state is not PluginState.RUNNING or loaded.instance is None:
                continue
            try:
                await loaded.instance.stop()
            except Exception:
                logger.exception("Plugin {!r} raised during stop", loaded.name)
            if loaded.context is not None:
                loaded.context._teardown()
            loaded.state = PluginState.STOPPED

    async def _load_one(self, discovered: DiscoveredPlugin) -> None:
        manifest = discovered.manifest
        record = LoadedPlugin(
            name=manifest.name,
            version=manifest.version,
            state=PluginState.DISCOVERED,
            source=discovered.source,
        )
        self._loaded.append(record)

        if manifest.name in self._settings.disabled:
            record.state = PluginState.STOPPED
            record.detail = "disabled in config"
            return
        try:
            if not core_satisfies(manifest.requires_core):
                raise RuntimeError(
                    f"needs core {manifest.requires_core}, which this build does not satisfy"
                )
            granted = self._resolve_grants(manifest.name, manifest.permissions)
            instance = discovered.factory()
            context = PluginContext(
                manifest.name,
                self._bus,
                self._tools,
                self._settings.settings.get(manifest.name, {}),
                granted,
            )
            await instance.setup(context)
            record.instance = instance
            record.context = context
            record.state = PluginState.LOADED
            await instance.start()
            record.state = PluginState.RUNNING
            logger.info(
                "Plugin {!r} v{} running ({})",
                manifest.name,
                manifest.version,
                discovered.source,
            )
        except Exception as exc:
            record.state = PluginState.FAILED
            record.detail = str(exc)
            if record.context is not None:
                record.context._teardown()  # roll back partial registration
            logger.warning("Plugin {!r} failed to load: {}", manifest.name, exc)

    def _resolve_grants(self, name: str, requested: list[str]) -> set[str]:
        if self._settings.auto_grant:
            return set(requested)
        allowed = set(self._settings.grants.get(name, []))
        missing = set(requested) - allowed
        if missing:
            raise RuntimeError(
                f"requests ungranted permission(s) {sorted(missing)}; "
                f"grant them under plugins.grants.{name}"
            )
        return allowed
