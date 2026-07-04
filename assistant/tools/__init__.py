"""Tool runtime: registry of executable capabilities exposed to the LLM.

Automation tools land in milestone 7 and plugin-contributed tools in
milestone 9; both register through this same registry.
"""

from assistant.tools.builtin import register_builtin_tools
from assistant.tools.registry import Tool, ToolRegistry

__all__ = ["Tool", "ToolRegistry", "register_builtin_tools"]
