"""Plugin framework: discovery, manifest, lifecycle, scoped context, manager."""

from assistant.plugins.base import BasePlugin
from assistant.plugins.context import PluginContext
from assistant.plugins.manager import LoadedPlugin, PluginManager

__all__ = ["BasePlugin", "LoadedPlugin", "PluginContext", "PluginManager"]
