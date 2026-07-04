"""Process management via psutil."""

from __future__ import annotations

from assistant.automation.common import SAFE, run_blocking, truncate
from assistant.config.settings import AutomationSettings
from assistant.models.tools import PermissionTier, ToolSpec
from assistant.tools.registry import ToolRegistry

_TOP_DEFAULT = 12


def register_process_tools(
    registry: ToolRegistry, settings: AutomationSettings
) -> None:
    import psutil

    def _list(limit: int) -> str:
        procs = []
        for proc in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                mem_mb = proc.info["memory_info"].rss / (1024 * 1024)
                procs.append((mem_mb, proc.info["pid"], proc.info["name"] or "?"))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        procs.sort(reverse=True)
        lines = [
            f"{pid:>7}  {mem:>8.1f} MB  {name}" for mem, pid, name in procs[:limit]
        ]
        return "PID       MEMORY  NAME\n" + "\n".join(lines)

    async def list_processes(limit: int = _TOP_DEFAULT) -> str:
        text = await run_blocking(_list, limit)
        return truncate(text, settings.max_output_chars)

    registry.register(
        ToolSpec(
            name="processes.list",
            description="List running processes by memory usage (highest first).",
            parameters_schema={
                "type": "object",
                "properties": {"limit": {"type": "integer"}},
            },
            tier=SAFE,
        ),
        list_processes,
    )

    def _kill(identifier: str) -> str:
        killed: list[str] = []
        by_pid = identifier.isdigit()
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = proc.info["name"] or ""
                matches = (
                    proc.info["pid"] == int(identifier)
                    if by_pid
                    else name.lower()
                    in {identifier.lower(), f"{identifier.lower()}.exe"}
                )
                if matches:
                    proc.terminate()
                    killed.append(f"{name} (pid {proc.info['pid']})")
            except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
                killed.append(
                    f"could not kill pid {proc.info.get('pid')}: {type(exc).__name__}"
                )
        return (
            "Terminated: " + ", ".join(killed)
            if killed
            else f"No process matched {identifier!r}."
        )

    async def kill_process(identifier: str) -> str:
        return await run_blocking(_kill, identifier)

    registry.register(
        ToolSpec(
            name="processes.kill",
            description="Terminate a process by PID or name.",
            parameters_schema={
                "type": "object",
                "properties": {"identifier": {"type": "string"}},
                "required": ["identifier"],
            },
            tier=PermissionTier.HIGH,
            requires_confirmation=True,
        ),
        kill_process,
    )
