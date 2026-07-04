"""Shell execution — PowerShell and CMD.

HIGH tier: arbitrary command execution is the single most dangerous
capability, so it always confirms and is checked against the blocked-command
policy before running. Output is captured and truncated; every run is
time-bounded so a hung command can't wedge the assistant.
"""

from __future__ import annotations

import subprocess

from assistant.automation.common import run_blocking, truncate
from assistant.config.settings import AutomationSettings
from assistant.models.tools import PermissionTier, ToolSpec
from assistant.security.policy import SecurityPolicy
from assistant.tools.registry import ToolRegistry


def _run(executable: list[str], command: str, timeout_s: float) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            [*executable, command],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return -1, f"(timed out after {timeout_s:g}s)"
    output = (completed.stdout or "") + (completed.stderr or "")
    return completed.returncode, output.strip() or "(no output)"


def register_shell_tools(
    registry: ToolRegistry, policy: SecurityPolicy, settings: AutomationSettings
) -> None:
    if not settings.shell_enabled:
        return

    def _make(name: str, label: str, argv: list[str]) -> None:
        async def handler(command: str) -> str:
            blocked = policy.command_blocked(command)
            if blocked is not None:
                return f"Refused: command matches the blocked pattern {blocked!r}."
            code, output = await run_blocking(
                _run, argv, command, settings.shell_timeout_s
            )
            body = truncate(output, settings.max_output_chars)
            return f"exit {code}\n{body}"

        registry.register(
            ToolSpec(
                name=name,
                description=f"Run a {label} command and return its output. Use carefully.",
                parameters_schema={
                    "type": "object",
                    "properties": {"command": {"type": "string"}},
                    "required": ["command"],
                },
                tier=PermissionTier.HIGH,
                requires_confirmation=True,
            ),
            handler,
        )

    _make(
        "shell.powershell",
        "PowerShell",
        ["powershell", "-NoProfile", "-NonInteractive", "-Command"],
    )
    _make("shell.cmd", "CMD", ["cmd", "/c"])
