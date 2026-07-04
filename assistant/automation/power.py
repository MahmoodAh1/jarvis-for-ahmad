"""Power control: lock, sleep, restart, shutdown.

Lock/sleep are MEDIUM; restart/shutdown are HIGH and fire on a cancelable
delay so the user (or ``power.cancel``) can abort.
"""

from __future__ import annotations

import ctypes
import subprocess

from assistant.automation.common import MEDIUM, run_blocking
from assistant.config.settings import AutomationSettings
from assistant.models.tools import PermissionTier, ToolSpec
from assistant.tools.registry import ToolRegistry


def register_power_tools(registry: ToolRegistry, settings: AutomationSettings) -> None:
    async def lock() -> str:
        await run_blocking(ctypes.windll.user32.LockWorkStation)
        return "Workstation locked."

    registry.register(
        ToolSpec(name="power.lock", description="Lock the workstation.", tier=MEDIUM),
        lock,
    )

    async def sleep() -> str:
        # SetSuspendState(Hibernate=0, ForceCritical=0, DisableWakeEvent=0)
        await run_blocking(ctypes.windll.powrprof.SetSuspendState, 0, 0, 0)
        return "Sleeping."

    registry.register(
        ToolSpec(
            name="power.sleep", description="Put the computer to sleep.", tier=MEDIUM
        ),
        sleep,
    )

    delay = settings.power_action_delay_s

    async def shutdown() -> str:
        await run_blocking(
            subprocess.run, ["shutdown", "/s", "/t", str(delay)], check=False
        )
        return f"Shutdown scheduled in {delay}s. Use power.cancel to abort."

    registry.register(
        ToolSpec(
            name="power.shutdown",
            description=f"Shut down the computer (after a {delay}s cancelable delay).",
            tier=PermissionTier.HIGH,
            requires_confirmation=True,
        ),
        shutdown,
    )

    async def restart() -> str:
        await run_blocking(
            subprocess.run, ["shutdown", "/r", "/t", str(delay)], check=False
        )
        return f"Restart scheduled in {delay}s. Use power.cancel to abort."

    registry.register(
        ToolSpec(
            name="power.restart",
            description=f"Restart the computer (after a {delay}s cancelable delay).",
            tier=PermissionTier.HIGH,
            requires_confirmation=True,
        ),
        restart,
    )

    async def cancel() -> str:
        completed = await run_blocking(
            subprocess.run, ["shutdown", "/a"], capture_output=True, text=True
        )
        if completed.returncode == 0:
            return "Cancelled the pending shutdown/restart."
        return "No shutdown or restart was pending."

    registry.register(
        ToolSpec(
            name="power.cancel",
            description="Cancel a pending shutdown or restart.",
            tier=MEDIUM,
        ),
        cancel,
    )
