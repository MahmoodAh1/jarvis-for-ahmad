"""Discover plugins from the local plugins directory and entry points.

A local plugin is a folder with ``plugin.yaml`` (manifest) and ``plugin.py``
exposing a ``Plugin`` class that subclasses BasePlugin. Pip-installed plugins
register under the ``jarvis.plugins`` entry-point group and provide the same
class plus a ``manifest`` attribute or a co-located plugin.yaml.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from assistant.core.errors import PluginError
from assistant.models.plugin import PluginManifest
from assistant.plugins.base import BasePlugin
from assistant.plugins.manifest import load_manifest

ENTRY_POINT_GROUP = "jarvis.plugins"


@dataclass
class DiscoveredPlugin:
    manifest: PluginManifest
    factory: Callable[[], BasePlugin]
    source: str


def _load_plugin_class(module_path: Path, module_name: str) -> type[BasePlugin]:
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise PluginError(f"cannot load plugin module {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    plugin_cls = getattr(module, "Plugin", None)
    if plugin_cls is None or not (
        isinstance(plugin_cls, type) and issubclass(plugin_cls, BasePlugin)
    ):
        raise PluginError(
            f"{module_path} must expose a 'Plugin' class subclassing BasePlugin"
        )
    return plugin_cls


def discover_local(plugins_dir: Path) -> list[DiscoveredPlugin]:
    if not plugins_dir.is_dir():
        return []
    found: list[DiscoveredPlugin] = []
    for child in sorted(plugins_dir.iterdir()):
        manifest_path = child / "plugin.yaml"
        module_path = child / "plugin.py"
        if not (manifest_path.is_file() and module_path.is_file()):
            continue
        try:
            manifest = load_manifest(manifest_path)

            def factory(
                mp: Path = module_path, name: str = manifest.name
            ) -> BasePlugin:
                return _load_plugin_class(mp, f"jarvis_plugin_{name}")()

            found.append(
                DiscoveredPlugin(manifest, factory, source=f"local:{child.name}")
            )
        except PluginError as exc:
            logger.warning("Skipping plugin folder {}: {}", child.name, exc)
    return found


def discover_entrypoints() -> list[DiscoveredPlugin]:
    from importlib.metadata import entry_points

    found: list[DiscoveredPlugin] = []
    for entry in entry_points(group=ENTRY_POINT_GROUP):
        try:
            plugin_cls = entry.load()
            if not (
                isinstance(plugin_cls, type) and issubclass(plugin_cls, BasePlugin)
            ):
                raise PluginError(f"entry point {entry.name} is not a BasePlugin")
            manifest = plugin_cls.manifest  # type: ignore[attr-defined]
            found.append(
                DiscoveredPlugin(
                    manifest, plugin_cls, source=f"entrypoint:{entry.name}"
                )
            )
        except Exception as exc:
            logger.warning("Skipping entry-point plugin {}: {}", entry.name, exc)
    return found


def discover_all(plugins_dir: Path) -> list[DiscoveredPlugin]:
    return discover_local(plugins_dir) + discover_entrypoints()
