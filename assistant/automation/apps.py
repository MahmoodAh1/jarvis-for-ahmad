"""Launch and close applications, open documents/URLs."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from assistant.automation.common import LOW, MEDIUM, run_blocking
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry


def _looks_like_target(name: str) -> bool:
    return name.startswith(("http://", "https://")) or Path(name).expanduser().exists()


def register_app_tools(registry: ToolRegistry) -> None:
    def _open(target: str) -> str:
        if _looks_like_target(target):
            expanded = (
                target if target.startswith("http") else str(Path(target).expanduser())
            )
            os.startfile(expanded)
            return f"Opened: {expanded}"
        # Resolve app names (notepad, chrome, code, ...) via the shell resolver.
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", f"Start-Process '{target}'"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if completed.returncode != 0:
            err = (completed.stderr or "").strip()
            return f"Could not open {target!r}: {err or 'not found'}"
        return f"Launched {target}."

    async def open_app(target: str) -> str:
        return await run_blocking(_open, target)

    registry.register(
        ToolSpec(
            name="apps.open",
            description="Open an application by name, or a document/URL by path.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "app name, file path, or URL",
                    }
                },
                "required": ["target"],
            },
            tier=LOW,
        ),
        open_app,
    )

    def _close(name: str) -> str:
        import psutil

        base = name.lower().removesuffix(".exe")
        closed = 0
        for proc in psutil.process_iter(["name"]):
            try:
                if (proc.info["name"] or "").lower().removesuffix(".exe") == base:
                    proc.terminate()
                    closed += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return (
            f"Closed {closed} instance(s) of {name}."
            if closed
            else f"No running app named {name!r}."
        )

    async def close_app(name: str) -> str:
        return await run_blocking(_close, name)

    registry.register(
        ToolSpec(
            name="apps.close",
            description="Close all instances of an application by name.",
            parameters_schema={
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
            tier=MEDIUM,
        ),
        close_app,
    )
