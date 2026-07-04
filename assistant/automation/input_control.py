"""Keyboard and mouse automation via pyautogui.

All MEDIUM tier: synthetic input can do real damage in the wrong window, so it
confirms unless the user disables MEDIUM confirmation. pyautogui is imported
lazily and its failsafe (slam the mouse to a corner to abort) stays on.
"""

from __future__ import annotations

from assistant.automation.common import MEDIUM, run_blocking
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry

_VALID_BUTTONS = {"left", "right", "middle"}


def register_input_tools(registry: ToolRegistry) -> None:
    def _pyautogui():
        import pyautogui

        pyautogui.FAILSAFE = True
        return pyautogui

    async def type_text(text: str) -> str:
        def _do() -> None:
            _pyautogui().write(text, interval=0.01)

        await run_blocking(_do)
        return f"Typed {len(text)} character(s)."

    registry.register(
        ToolSpec(
            name="input.type_text",
            description="Type text into the currently focused window.",
            parameters_schema={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            tier=MEDIUM,
        ),
        type_text,
    )

    async def press_keys(keys: str) -> str:
        combo = [k.strip().lower() for k in keys.replace("+", " ").split() if k.strip()]
        if not combo:
            return "No keys given."

        def _do() -> None:
            _pyautogui().hotkey(*combo)

        await run_blocking(_do)
        return f"Pressed {'+'.join(combo)}."

    registry.register(
        ToolSpec(
            name="input.press_keys",
            description="Press a key combination, e.g. 'ctrl+s' or 'alt+tab'.",
            parameters_schema={
                "type": "object",
                "properties": {"keys": {"type": "string"}},
                "required": ["keys"],
            },
            tier=MEDIUM,
        ),
        press_keys,
    )

    async def click_mouse(
        button: str = "left", x: int | None = None, y: int | None = None
    ) -> str:
        if button not in _VALID_BUTTONS:
            return f"Invalid button {button!r}; use one of {sorted(_VALID_BUTTONS)}."

        def _do() -> None:
            pg = _pyautogui()
            if x is not None and y is not None:
                pg.click(x=x, y=y, button=button)
            else:
                pg.click(button=button)

        await run_blocking(_do)
        where = f" at ({x}, {y})" if x is not None and y is not None else ""
        return f"{button.capitalize()} click{where}."

    registry.register(
        ToolSpec(
            name="input.click",
            description="Click the mouse, optionally at absolute screen coordinates.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "button": {"type": "string", "enum": sorted(_VALID_BUTTONS)},
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                },
            },
            tier=MEDIUM,
        ),
        click_mouse,
    )
