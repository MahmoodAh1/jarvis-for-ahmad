"""Windows toast notifications via a PowerShell WinRT snippet (no extra deps)."""

from __future__ import annotations

import subprocess

from assistant.automation.common import LOW, run_blocking
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry

# Uses the Windows.UI.Notifications WinRT API from PowerShell so we don't take
# on a fragile toast dependency. {title}/{body} are escaped before formatting.
_TOAST_SCRIPT = """
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null
$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(
    [Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$texts = $template.GetElementsByTagName('text')
$texts.Item(0).AppendChild($template.CreateTextNode('{title}')) > $null
$texts.Item(1).AppendChild($template.CreateTextNode('{body}')) > $null
$toast = [Windows.UI.Notifications.ToastNotification]::new($template)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Jarvis').Show($toast)
"""


def _escape(text: str) -> str:
    return text.replace("'", "''").replace("\n", " ").replace("{", "").replace("}", "")


def show_toast(title: str, body: str = "") -> str:
    """Show a Windows toast synchronously. Reusable by any subsystem."""
    script = _TOAST_SCRIPT.replace("{title}", _escape(title)).replace(
        "{body}", _escape(body)
    )
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if completed.returncode != 0:
        return f"Notification failed: {(completed.stderr or '').strip()}"
    return "Notification shown."


async def show_toast_async(title: str, body: str = "") -> str:
    return await run_blocking(show_toast, title, body)


def register_notification_tools(registry: ToolRegistry) -> None:
    async def notify(title: str, body: str = "") -> str:
        return await show_toast_async(title, body)

    registry.register(
        ToolSpec(
            name="notifications.show",
            description="Show a Windows toast notification.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["title"],
            },
            tier=LOW,
        ),
        notify,
    )
