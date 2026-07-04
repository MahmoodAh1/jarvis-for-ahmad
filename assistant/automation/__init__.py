"""Windows automation tools.

``register_automation_tools`` wires every capability area into the tool
registry, each guarded so a single failing module (e.g. a missing optional
dependency on a given machine) degrades that area to unavailable rather than
taking the whole assistant down.
"""

from __future__ import annotations

from collections.abc import Callable

from loguru import logger

from assistant.automation.apps import register_app_tools
from assistant.automation.clipboard import register_clipboard_tools
from assistant.automation.files import register_file_tools
from assistant.automation.input_control import register_input_tools
from assistant.automation.media import register_media_tools
from assistant.automation.notifications import register_notification_tools
from assistant.automation.power import register_power_tools
from assistant.automation.processes import register_process_tools
from assistant.automation.shell import register_shell_tools
from assistant.automation.windows_mgmt import register_window_tools
from assistant.config.settings import AutomationSettings
from assistant.security.policy import SecurityPolicy
from assistant.tools.registry import ToolRegistry

__all__ = ["register_automation_tools"]


def register_automation_tools(
    registry: ToolRegistry,
    policy: SecurityPolicy,
    settings: AutomationSettings,
) -> None:
    if not settings.enabled:
        logger.info("Automation tools disabled by config")
        return

    modules: list[tuple[str, Callable[[], None]]] = [
        ("files", lambda: register_file_tools(registry, policy)),
        ("apps", lambda: register_app_tools(registry)),
        ("windows", lambda: register_window_tools(registry, settings)),
        ("input", lambda: register_input_tools(registry)),
        ("clipboard", lambda: register_clipboard_tools(registry, settings)),
        ("media", lambda: register_media_tools(registry)),
        ("power", lambda: register_power_tools(registry, settings)),
        ("shell", lambda: register_shell_tools(registry, policy, settings)),
        ("processes", lambda: register_process_tools(registry, settings)),
        ("notifications", lambda: register_notification_tools(registry)),
    ]
    loaded = 0
    for name, register in modules:
        try:
            register()
            loaded += 1
        except Exception as exc:
            logger.warning("Automation module {!r} unavailable: {}", name, exc)
    logger.info("Automation: {}/{} tool modules loaded", loaded, len(modules))
