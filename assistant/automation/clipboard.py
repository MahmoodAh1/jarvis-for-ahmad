"""Clipboard access via pyperclip."""

from __future__ import annotations

from assistant.automation.common import LOW, SAFE, run_blocking, truncate
from assistant.config.settings import AutomationSettings
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry


def register_clipboard_tools(
    registry: ToolRegistry, settings: AutomationSettings
) -> None:
    import pyperclip

    async def get_clipboard() -> str:
        text = await run_blocking(pyperclip.paste)
        if not text:
            return "Clipboard is empty (or holds non-text content)."
        return truncate(text, settings.max_output_chars)

    registry.register(
        ToolSpec(
            name="clipboard.get",
            description="Read the current text contents of the clipboard.",
            tier=SAFE,
        ),
        get_clipboard,
    )

    async def set_clipboard(text: str) -> str:
        await run_blocking(pyperclip.copy, text)
        return f"Copied {len(text)} character(s) to the clipboard."

    registry.register(
        ToolSpec(
            name="clipboard.set",
            description="Replace the clipboard contents with the given text.",
            parameters_schema={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            tier=LOW,
        ),
        set_clipboard,
    )
