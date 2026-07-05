"""Interactive terminal chat — the assistant's first user-facing surface.

Runs as a kernel component: a daemon thread pumps stdin lines into the event
loop (a blocked ``readline`` can't be cancelled on Windows, and a daemon
thread dies with the process instead of hanging shutdown). Works both
interactively and with piped input (EOF exits cleanly).
"""

from __future__ import annotations

import asyncio
import sys
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

from loguru import logger
from rich.console import Console

from assistant.brain.orchestrator import Orchestrator
from assistant.core.errors import JarvisError
from assistant.llm.usage import UsageTracker
from assistant.tools.registry import ToolRegistry
from assistant.utils.aio import spawn

if TYPE_CHECKING:
    from assistant.memory.manager import MemoryManager
    from assistant.plugins.manager import PluginManager
    from assistant.security.confirmations import ConfirmationService

_HELP = """commands:
  /help             show this help
  /tools            list available tools
  /plugins          list loaded plugins and their status
  /usage            show today's LLM usage
  /memory           list recent long-term memories
  /memory maintain  run decay + consolidation now
  /exit             quit (also /quit or Ctrl+C)"""


class _StdinReader:
    """Daemon thread pushing stdin lines into an asyncio queue."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[str | None] = asyncio.Queue()
        self._loop = asyncio.get_running_loop()
        threading.Thread(target=self._pump, name="stdin-reader", daemon=True).start()

    def _pump(self) -> None:
        while True:
            line = sys.stdin.readline()
            self._loop.call_soon_threadsafe(
                self._queue.put_nowait, line if line else None
            )
            if not line:  # EOF
                return

    async def readline(self) -> str | None:
        return await self._queue.get()


class TerminalChat:
    name = "terminal-chat"

    def __init__(
        self,
        orchestrator: Orchestrator,
        usage: UsageTracker,
        tools: ToolRegistry,
        *,
        memory: MemoryManager | None = None,
        confirmations: ConfirmationService | None = None,
        plugins: PluginManager | None = None,
        on_exit: Callable[[str], None],
    ) -> None:
        self._orchestrator = orchestrator
        self._usage = usage
        self._tools = tools
        self._memory = memory
        self._confirmations = confirmations
        self._plugins = plugins
        self._on_exit = on_exit
        self._task: asyncio.Task[None] | None = None
        self._reader: _StdinReader | None = None
        self._console = Console()

    async def start(self) -> None:
        self._reader = _StdinReader()
        if self._confirmations is not None:
            self._confirmations.register_prompt(self._confirm)
        self._task = spawn(self._loop(), name="terminal-chat")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()

    async def _loop(self) -> None:
        console = self._console
        console.print(
            "\n[bold]Jarvis[/bold] is ready — type a message, [dim]/help[/dim] for commands.\n"
        )
        reader = self._reader
        assert reader is not None  # created in start()
        while True:
            console.print("[bold green]you[/bold green] > ", end="")
            line = await reader.readline()
            if line is None:
                self._on_exit("stdin closed")
                return
            text = line.strip()
            if not text:
                continue
            if text in {"/exit", "/quit"}:
                self._on_exit("user exit")
                return
            if text == "/help":
                console.print(_HELP)
                continue
            if text == "/tools":
                for name in self._tools.names():
                    console.print(f"  {name}")
                continue
            if text == "/plugins":
                self._show_plugins()
                continue
            if text.startswith("/memory"):
                await self._memory_command(text)
                continue
            if text == "/usage":
                summary = self._usage.today()
                console.print(
                    f"  {summary.calls} calls, {summary.input_tokens} in / "
                    f"{summary.output_tokens} out tokens, ${summary.cost_usd:.4f}"
                )
                continue
            await self._respond(text)

    def _show_plugins(self) -> None:
        console = self._console
        if self._plugins is None:
            console.print("  plugins are disabled")
            return
        statuses = self._plugins.statuses()
        if not statuses:
            console.print("  no plugins discovered")
            return
        for plugin in statuses:
            colour = {"running": "green", "failed": "red"}.get(
                plugin.state.value, "yellow"
            )
            detail = f" — {plugin.detail}" if plugin.detail else ""
            console.print(
                f"  [{colour}]{plugin.state.value:<10}[/{colour}] "
                f"{plugin.name} v{plugin.version}{detail}",
                highlight=False,
            )

    async def _memory_command(self, text: str) -> None:
        console = self._console
        if self._memory is None:
            console.print("  memory is disabled (memory.enabled: false)")
            return
        if text.strip() == "/memory maintain":
            report = await self._memory.run_maintenance()
            console.print(
                f"  archived {report.archived}, "
                f"consolidated {report.consolidated_clusters} cluster(s)"
            )
            return
        records = await self._memory.list_recent(15)
        if not records:
            console.print("  no memories yet — they accumulate as you chat")
            return
        for record in records:
            console.print(
                f"  [dim]{record.type.value:<10} imp {record.importance:>2}[/dim] "
                f"{record.content}",
                highlight=False,
            )

    async def _confirm(self, description: str) -> bool:
        """Confirmation prompt surface — called mid-turn by the security gate.

        The main loop is awaiting the turn while this runs, so reading from
        the shared stdin queue here is race-free.
        """
        assert self._reader is not None
        self._console.print(
            f"\n[bold yellow]confirm[/bold yellow] {description} [dim](y/N)[/dim] ",
            end="",
        )
        line = await self._reader.readline()
        return (line or "").strip().lower() in {"y", "yes"}

    async def _respond(self, text: str) -> None:
        console = self._console
        console.print("[bold cyan]jarvis[/bold cyan] > ", end="")
        try:
            async for delta in self._orchestrator.stream_turn(text):
                # Raw write: rich would interpret model output as markup.
                sys.stdout.write(delta)
                sys.stdout.flush()
            sys.stdout.write("\n")
            sys.stdout.flush()
        except JarvisError as exc:
            console.print(f"\n[red]error:[/red] {exc}")
        except Exception:
            logger.exception("Turn failed unexpectedly")
            console.print("\n[red]error:[/red] something broke — details in the log.")
