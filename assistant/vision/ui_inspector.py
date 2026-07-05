"""Windows UI Automation tree inspection (uiautomation).

The accessibility tree gives exact control names and clickable coordinates —
the reliable way to target "the Save button" versus pixel-hunting a
screenshot. COM lives on the worker thread; results are plain dataclasses.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from assistant.automation.common import run_blocking

_INTERESTING = {
    "ButtonControl",
    "EditControl",
    "TextControl",
    "CheckBoxControl",
    "RadioButtonControl",
    "ComboBoxControl",
    "MenuItemControl",
    "TabItemControl",
    "HyperlinkControl",
    "ListItemControl",
}
_MAX_ELEMENTS = 60


@dataclass(frozen=True)
class UIElement:
    control_type: str
    name: str
    center: tuple[int, int]


def format_elements(window_title: str, elements: list[UIElement]) -> str:
    if not elements:
        return f"No interactive elements found in {window_title!r}."
    lines = [f"Interactive elements in {window_title!r}:"]
    for el in elements:
        kind = el.control_type.replace("Control", "")
        lines.append(f"- {kind}: {el.name!r} at ({el.center[0]}, {el.center[1]})")
    return "\n".join(lines)


def _walk(control: Any, depth: int, out: list[UIElement]) -> None:
    if len(out) >= _MAX_ELEMENTS or depth > 25:
        return
    for child in control.GetChildren():
        type_name = child.ControlTypeName
        name = (child.Name or "").strip()
        if type_name in _INTERESTING and name:
            rect = child.BoundingRectangle
            if rect and not rect.isempty():
                out.append(
                    UIElement(
                        control_type=type_name,
                        name=name[:80],
                        center=(rect.xcenter(), rect.ycenter()),
                    )
                )
        _walk(child, depth + 1, out)
        if len(out) >= _MAX_ELEMENTS:
            return


def _inspect_sync(title_substring: str | None) -> tuple[str, list[UIElement]]:
    import uiautomation as auto

    if title_substring:
        window = auto.WindowControl(searchDepth=1, SubName=title_substring)
        if not window.Exists(maxSearchSeconds=1):
            return title_substring, []
    else:
        # GetForegroundControl returns a Control; GetForegroundWindow is a raw HWND.
        window = auto.GetForegroundControl()
        if window is None:
            return "(foreground)", []
    elements: list[UIElement] = []
    _walk(window, 0, elements)
    return window.Name or "(untitled)", elements


async def inspect_window(
    title_substring: str | None = None,
) -> tuple[str, list[UIElement]]:
    return await run_blocking(_inspect_sync, title_substring)
