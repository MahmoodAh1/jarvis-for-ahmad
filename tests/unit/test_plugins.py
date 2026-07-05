"""Plugin framework: manifest, version check, discovery, manager, context."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from assistant.config.settings import PluginsSettings
from assistant.core.errors import PermissionDeniedError, PluginError
from assistant.core.events.bus import EventBus
from assistant.models.plugin import PluginState
from assistant.models.tools import ToolSpec
from assistant.plugins.context import PluginContext
from assistant.plugins.discovery import discover_local
from assistant.plugins.manager import PluginManager
from assistant.plugins.manifest import core_satisfies, load_manifest
from assistant.tools.registry import ToolRegistry

REPO_PLUGINS = Path(__file__).resolve().parents[2] / "plugins"


# --- manifest & version -------------------------------------------------------


def test_load_bundled_manifest() -> None:
    manifest = load_manifest(REPO_PLUGINS / "calculator" / "plugin.yaml")
    assert manifest.name == "calculator"
    assert manifest.version == "1.0.0"


def test_invalid_manifest_raises(tmp_path: Path) -> None:
    (tmp_path / "plugin.yaml").write_text(
        "name: Bad Name!\nversion: x\n", encoding="utf-8"
    )
    with pytest.raises(PluginError):
        load_manifest(tmp_path / "plugin.yaml")


@pytest.mark.parametrize(
    ("requirement", "satisfied"),
    [(">=0.1", True), (">=0.0.1", True), (">99.0", False), ("==0.1.0", True)],
)
def test_core_version_check(requirement: str, satisfied: bool) -> None:
    assert core_satisfies(requirement) is satisfied


# --- discovery ----------------------------------------------------------------


def test_discovers_bundled_plugins() -> None:
    names = {p.manifest.name for p in discover_local(REPO_PLUGINS)}
    assert {"calculator", "unit_convert", "system_info"} <= names


def test_ignores_non_plugin_folders(tmp_path: Path) -> None:
    (tmp_path / "notaplugin").mkdir()
    assert discover_local(tmp_path) == []


# --- context ------------------------------------------------------------------


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    bus = EventBus()
    yield bus
    await bus.stop()


def test_context_requires_namespaced_tool_names(bus: EventBus) -> None:
    ctx = PluginContext("calc", bus, ToolRegistry(), {}, set())

    async def handler() -> str:
        return "x"

    with pytest.raises(PluginError, match=r"calc\."):
        ctx.register_tool(ToolSpec(name="evaluate", description="x"), handler)


def test_context_permission_enforcement(bus: EventBus) -> None:
    ctx = PluginContext("p", bus, ToolRegistry(), {}, {"network"})
    assert ctx.granted("network")
    ctx.require("network")  # no raise
    with pytest.raises(PermissionDeniedError, match=r"system\.read"):
        ctx.require("system.read")


def test_context_teardown_unregisters_tools(bus: EventBus) -> None:
    registry = ToolRegistry()
    ctx = PluginContext("p", bus, registry, {}, set())

    async def handler() -> str:
        return "x"

    ctx.register_tool(ToolSpec(name="p.do", description="x"), handler)
    assert "p.do" in registry
    ctx._teardown()
    assert "p.do" not in registry


# --- manager ------------------------------------------------------------------


async def test_manager_loads_bundled_plugins(bus: EventBus) -> None:
    registry = ToolRegistry()
    manager = PluginManager(PluginsSettings(), bus, registry, REPO_PLUGINS)
    await manager.start()
    try:
        running = {p.name for p in manager.statuses() if p.state is PluginState.RUNNING}
        assert {"calculator", "unit_convert", "system_info"} <= running
        assert "calculator.evaluate" in registry
        assert "system_info.status" in registry
    finally:
        await manager.stop()


async def test_manager_respects_disabled_list(bus: EventBus) -> None:
    registry = ToolRegistry()
    manager = PluginManager(
        PluginsSettings(disabled=["calculator"]), bus, registry, REPO_PLUGINS
    )
    await manager.start()
    try:
        assert "calculator.evaluate" not in registry
        calc = next(p for p in manager.statuses() if p.name == "calculator")
        assert calc.state is PluginState.STOPPED
    finally:
        await manager.stop()


async def test_manager_denies_ungranted_permission(bus: EventBus) -> None:
    registry = ToolRegistry()
    # auto_grant off and no grant for system_info -> it needs system.read -> fails
    manager = PluginManager(
        PluginsSettings(auto_grant=False), bus, registry, REPO_PLUGINS
    )
    await manager.start()
    try:
        info = next(p for p in manager.statuses() if p.name == "system_info")
        assert info.state is PluginState.FAILED
        assert "system.read" in info.detail
        assert "system_info.status" not in registry  # nothing leaked
        # calculator needs no permissions, still runs
        assert "calculator.evaluate" in registry
    finally:
        await manager.stop()


async def test_broken_plugin_is_isolated(tmp_path: Path, bus: EventBus) -> None:
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "plugin.yaml").write_text(
        "name: broken\nversion: 1.0.0\ndescription: boom\n", encoding="utf-8"
    )
    (broken / "plugin.py").write_text(
        "from assistant.plugins.sdk import BasePlugin\n"
        "class Plugin(BasePlugin):\n"
        "    async def setup(self, ctx):\n"
        "        raise RuntimeError('kaboom')\n",
        encoding="utf-8",
    )
    good = tmp_path / "good"
    good.mkdir()
    (good / "plugin.yaml").write_text(
        "name: good\nversion: 1.0.0\ndescription: ok\n", encoding="utf-8"
    )
    (good / "plugin.py").write_text(
        "from assistant.plugins.sdk import BasePlugin, ToolSpec, PermissionTier\n"
        "class Plugin(BasePlugin):\n"
        "    async def setup(self, ctx):\n"
        "        async def h() -> str: return 'ok'\n"
        "        ctx.register_tool(ToolSpec(name='good.ping', description='p',"
        " tier=PermissionTier.SAFE), h)\n",
        encoding="utf-8",
    )
    registry = ToolRegistry()
    manager = PluginManager(PluginsSettings(), bus, registry, tmp_path)
    await manager.start()
    try:
        states = {p.name: p.state for p in manager.statuses()}
        assert states["broken"] is PluginState.FAILED
        assert states["good"] is PluginState.RUNNING  # boot continued
        assert "good.ping" in registry
    finally:
        await manager.stop()
