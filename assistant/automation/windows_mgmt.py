"""Window management via the Win32 API (pywin32)."""

from __future__ import annotations

from assistant.automation.common import MEDIUM, SAFE, run_blocking, truncate
from assistant.config.settings import AutomationSettings
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry


def register_window_tools(registry: ToolRegistry, settings: AutomationSettings) -> None:
    import win32con
    import win32gui

    def _visible_windows() -> list[tuple[int, str]]:
        found: list[tuple[int, str]] = []

        def _cb(hwnd: int, _extra: object) -> None:
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if title:
                    found.append((hwnd, title))

        win32gui.EnumWindows(_cb, None)
        return found

    async def list_windows() -> str:
        windows = await run_blocking(_visible_windows)
        if not windows:
            return "No visible windows."
        text = "\n".join(f"{title}" for _hwnd, title in windows)
        return truncate(text, settings.max_output_chars)

    registry.register(
        ToolSpec(
            name="windows.list",
            description="List the titles of all visible windows.",
            tier=SAFE,
        ),
        list_windows,
    )

    def _find(title_substring: str) -> int | None:
        for hwnd, title in _visible_windows():
            if title_substring.lower() in title.lower():
                return hwnd
        return None

    def _apply(title_substring: str, action: str) -> str:
        hwnd = _find(title_substring)
        if hwnd is None:
            return f"No visible window matching {title_substring!r}."
        title = win32gui.GetWindowText(hwnd)
        if action == "focus":
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
        elif action == "minimize":
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        elif action == "maximize":
            win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
        return f"{action.capitalize()}d window: {title}"

    for action in ("focus", "minimize", "maximize"):

        async def handler(title: str, _action: str = action) -> str:
            return await run_blocking(_apply, title, _action)

        registry.register(
            ToolSpec(
                name=f"windows.{action}",
                description=f"{action.capitalize()} the first visible window whose title matches.",
                parameters_schema={
                    "type": "object",
                    "properties": {"title": {"type": "string"}},
                    "required": ["title"],
                },
                tier=MEDIUM,
            ),
            handler,
        )
