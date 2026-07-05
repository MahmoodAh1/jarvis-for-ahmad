"""System information plugin — CPU, memory, disk, and battery.

Demonstrates permission scopes: the manifest declares ``system.read`` and the
plugin calls ``ctx.require`` before registering, so it refuses to run without
the grant instead of silently exposing host telemetry.
"""

from __future__ import annotations

from assistant.plugins.sdk import BasePlugin, PermissionTier, PluginContext, ToolSpec


def _format_report() -> str:
    import psutil

    lines: list[str] = []
    lines.append(
        f"CPU: {psutil.cpu_percent(interval=0.2):.0f}% across {psutil.cpu_count()} cores"
    )
    mem = psutil.virtual_memory()
    lines.append(
        f"Memory: {mem.percent:.0f}% used "
        f"({mem.used / 1e9:.1f} / {mem.total / 1e9:.1f} GB)"
    )
    disk = psutil.disk_usage("/")
    lines.append(
        f"Disk (/): {disk.percent:.0f}% used "
        f"({disk.used / 1e9:.0f} / {disk.total / 1e9:.0f} GB)"
    )
    battery = psutil.sensors_battery()
    if battery is not None:
        state = "charging" if battery.power_plugged else "on battery"
        lines.append(f"Battery: {battery.percent:.0f}% ({state})")
    return "\n".join(lines)


class Plugin(BasePlugin):
    async def setup(self, ctx: PluginContext) -> None:
        ctx.require("system.read")

        async def system_status() -> str:
            import asyncio

            return await asyncio.to_thread(_format_report)

        ctx.register_tool(
            ToolSpec(
                name="system_info.status",
                description="Report current CPU, memory, disk, and battery status.",
                tier=PermissionTier.SAFE,
            ),
            system_status,
        )
