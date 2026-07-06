"""Entry point: ``python -m assistant`` / ``jarvis``.

Default action boots the kernel with the brain and terminal chat attached —
a working conversational assistant in the terminal. ``--doctor`` runs
environment readiness checks and exits.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import sys
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from assistant import __version__
from assistant.automation import register_automation_tools
from assistant.brain.orchestrator import Orchestrator
from assistant.config.loader import load_settings
from assistant.config.settings import AppSettings
from assistant.core.components import CallbackComponent
from assistant.core.errors import ConfigError, JarvisError, KernelError
from assistant.core.kernel import Kernel
from assistant.database.engine import Database
from assistant.llm.registry import ProviderRegistry
from assistant.llm.router import ModelRouter
from assistant.llm.usage import UsageTracker
from assistant.memory.consolidation import Consolidator
from assistant.memory.embeddings import FastEmbedEmbedder
from assistant.memory.extractor import MemoryExtractor
from assistant.memory.manager import MemoryManager
from assistant.memory.stores.vector import VectorStore
from assistant.plugins.manager import PluginManager
from assistant.security.audit import AuditLog
from assistant.security.confirmations import ConfirmationService
from assistant.security.service import SecurityService
from assistant.security.vault import SecretVault
from assistant.services.productivity import ProductivityService
from assistant.tools import ToolRegistry, register_builtin_tools
from assistant.ui.repl import TerminalChat
from assistant.utils.crash import install_crash_handler
from assistant.utils.logging import setup_logging
from assistant.vision import register_vision_tools
from assistant.voice import build_voice_pipeline
from assistant.web import register_web_tools


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    hard: bool  # failed hard checks fail the doctor; soft ones only warn
    detail: str


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="jarvis", description="Jarvis — local-first AI assistant for Windows"
    )
    parser.add_argument("--profile", help="configuration profile name")
    parser.add_argument("--config-dir", type=Path, help="alternative config directory")
    parser.add_argument("--debug", action="store_true", help="verbose logging")
    parser.add_argument(
        "--no-ui", action="store_true", help="run in the terminal instead of the GUI"
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="run environment readiness checks and exit",
    )
    parser.add_argument(
        "--set-secret",
        metavar="NAME",
        help="store a secret (e.g. GROQ_API_KEY) in the system credential vault and exit",
    )
    parser.add_argument("--version", action="version", version=f"jarvis {__version__}")
    return parser.parse_args(argv)


def _set_secret(name: str) -> int:
    import getpass

    try:
        if sys.stdin.isatty():
            value = getpass.getpass(f"Value for {name}: ")
        else:
            # Piped/scripted input: Windows getpass reads the console device
            # and would hang forever on a pipe.
            value = sys.stdin.readline().strip()
    except (EOFError, KeyboardInterrupt):
        print("aborted", file=sys.stderr)
        return 2
    if not value:
        print("error: empty value — nothing stored", file=sys.stderr)
        return 2
    try:
        SecretVault().set(name, value)
    except JarvisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Stored {name} in the system credential vault.")
    return 0


def _force_utf8_console() -> None:
    # The legacy Windows console is cp1252; tool output and streamed model
    # text routinely contain characters it can't encode. Fail-open: if the
    # stream can't be reconfigured, leave it as-is.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):
                reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _force_utf8_console()
    args = _parse_args(argv)
    if args.set_secret:
        return _set_secret(args.set_secret)
    try:
        settings = load_settings(config_dir=args.config_dir, profile=args.profile)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.debug:
        settings.app.debug = True

    try:
        settings.paths.data_dir.mkdir(parents=True, exist_ok=True)
        settings.paths.logs_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"error: cannot create runtime directories: {exc}", file=sys.stderr)
        return 2

    # In chat mode the terminal is the conversation surface — keep it quiet;
    # full detail still goes to the log file. --debug and --doctor show all.
    console_level = None if (args.doctor or settings.app.debug) else "WARNING"
    setup_logging(
        settings.logging,
        settings.paths.logs_dir,
        debug=settings.app.debug,
        console_level=console_level,
    )
    install_crash_handler(settings.paths.logs_dir)
    logger.info("Jarvis {} — profile {!r}", __version__, settings.app.profile)

    if args.doctor:
        return _doctor(settings)
    use_gui = settings.ui.enabled and not args.no_ui
    return _run_kernel(settings, use_gui=use_gui)


async def _close_web_client() -> None:
    from assistant.web.client import close_client

    await close_client()


@dataclass
class Assembly:
    kernel: Kernel
    orchestrator: Orchestrator
    usage: UsageTracker
    tools: ToolRegistry
    memory: MemoryManager | None
    confirmations: ConfirmationService
    plugin_manager: PluginManager


def _build_assembly(settings: AppSettings) -> Assembly:
    """Composition root: build every component and wire the kernel (no surface)."""
    kernel = Kernel(settings, hard_exit_after_s=15.0)

    vault = SecretVault()
    provider_registry = ProviderRegistry(settings.llm, secrets=vault)
    usage = UsageTracker(settings.paths.data_dir)
    router = ModelRouter(settings.llm, provider_registry, usage)
    tools = ToolRegistry()
    register_builtin_tools(tools, usage)

    db = Database(settings.sqlite_path())
    audit = AuditLog(db)
    confirmations = ConfirmationService(
        kernel.bus, timeout_s=settings.security.confirmation_timeout_s
    )
    security = SecurityService(settings.security, confirmations, audit)
    register_automation_tools(tools, security.policy, settings.automation)
    register_web_tools(tools, settings.web)
    register_vision_tools(
        tools, router, settings.vision, settings.paths.data_dir / "screenshots"
    )

    memory: MemoryManager | None = None
    if settings.memory.enabled:
        memory = MemoryManager(
            settings,
            db,
            VectorStore(settings.chroma_path()),
            FastEmbedEmbedder(
                settings.memory.embedding_model,
                cache_dir=settings.paths.data_dir / "models",
            ),
            MemoryExtractor(
                router, max_per_exchange=settings.memory.max_new_memories_per_turn
            ),
            Consolidator(router),
        )
    orchestrator = Orchestrator(
        settings, router, tools, kernel.bus, memory=memory, security=security
    )

    if settings.agents.enabled:
        from assistant.agents.system import MultiAgentSystem
        from assistant.brain.tool_executor import ToolExecutor

        agent_executor = ToolExecutor(
            tools,
            kernel.bus,
            timeout_s=settings.brain.tool_timeout_s,
            security=security,
        )
        MultiAgentSystem(
            router, tools, kernel.bus, settings.agents, agent_executor
        ).register_tool(tools)

    # Registered first so it stops last: providers must outlive their users
    # (shutdown-time memory extraction still needs the fast model), and the
    # database must outlive everything that audits or persists.
    kernel.add_component(
        CallbackComponent("llm-providers", on_stop=provider_registry.close_all)
    )
    kernel.add_component(CallbackComponent("web-client", on_stop=_close_web_client))
    kernel.add_component(
        CallbackComponent("database", on_start=db.init, on_stop=db.dispose)
    )
    if memory is not None:
        kernel.add_component(memory)

    from assistant.automation.notifications import show_toast_async

    kernel.add_component(ProductivityService(db, kernel.bus, tools, show_toast_async))

    plugin_manager = PluginManager(
        settings.plugins, kernel.bus, tools, settings.paths.plugins_dir
    )
    kernel.add_component(plugin_manager)

    voice = build_voice_pipeline(settings, kernel.bus, orchestrator, vault)
    if voice is not None:
        kernel.add_component(voice)

    return Assembly(
        kernel=kernel,
        orchestrator=orchestrator,
        usage=usage,
        tools=tools,
        memory=memory,
        confirmations=confirmations,
        plugin_manager=plugin_manager,
    )


def _run_kernel(settings: AppSettings, *, use_gui: bool) -> int:
    """Build the assembly and run it under the chosen surface (GUI or terminal)."""
    try:
        assembly = _build_assembly(settings)
    except Exception as exc:
        logger.exception("Failed to assemble Jarvis")
        print(f"error: could not start: {exc}", file=sys.stderr)
        return 1

    if use_gui:
        return _run_gui_surface(assembly)
    return _run_terminal_surface(assembly)


def _run_terminal_surface(assembly: Assembly) -> int:
    kernel = assembly.kernel
    kernel.add_component(
        TerminalChat(
            assembly.orchestrator,
            assembly.usage,
            assembly.tools,
            memory=assembly.memory,
            confirmations=assembly.confirmations,
            plugins=assembly.plugin_manager,
            on_exit=kernel.request_shutdown,
        )
    )
    try:
        asyncio.run(kernel.run())
    except KeyboardInterrupt:
        logger.info("Interrupted — goodbye.")
    except KernelError as exc:
        logger.error("Kernel failed: {}", exc)
        return 1
    return 0


def _run_gui_surface(assembly: Assembly) -> int:
    """Serve the backend for the desktop UI over HTTP + WebSocket."""
    try:
        from assistant.server.component import ApiServer, find_free_port
    except ImportError as exc:
        logger.error("API server unavailable ({}); falling back to terminal", exc)
        return _run_terminal_surface(assembly)

    kernel = assembly.kernel
    host = "127.0.0.1"
    port = find_free_port(host, 8765)
    server = ApiServer(
        assembly.kernel.settings,
        kernel.bus,
        assembly.orchestrator,
        assembly.usage,
        assembly.tools,
        memory=assembly.memory,
        plugins=assembly.plugin_manager,
        confirmations=assembly.confirmations,
        host=host,
        port=port,
    )
    kernel.add_component(server)

    print(f"\n  Jarvis backend running at {server.url}")
    print("  Launch the desktop UI:  cd desktop && npm run tauri dev")
    print("  (or open the web UI:    cd desktop && npm run dev)\n")

    try:
        asyncio.run(kernel.run())
    except KeyboardInterrupt:
        logger.info("Interrupted — goodbye.")
    except KernelError as exc:
        logger.error("Kernel failed: {}", exc)
        return 1
    return 0


def _writable(path: Path) -> tuple[bool, str]:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-probe"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        return False, f"{path}: {exc}"
    return True, str(path)


def _required_keys(settings: AppSettings) -> dict[str, str]:
    """Env-var name -> what needs it, for everything the active config uses."""
    keys: dict[str, str] = {}
    roles = settings.llm.roles
    for role_name, role in (
        ("chat", roles.chat),
        ("fast", roles.fast),
        ("vision", roles.vision),
    ):
        provider = settings.llm.providers[role.provider]
        if provider.api_key_env:
            keys.setdefault(provider.api_key_env, f"llm.{role_name} ({role.provider})")
    if settings.voice.enabled:
        keys.setdefault(settings.voice.tts.api_key_env, "voice TTS (cartesia)")
        if settings.voice.stt.engine == "cartesia":
            keys.setdefault(settings.voice.stt.api_key_env, "voice STT (cartesia)")
    return keys


def _doctor(settings: AppSettings) -> int:
    from rich.console import Console
    from rich.table import Table

    checks: list[Check] = [
        Check(
            "Python >= 3.13", sys.version_info >= (3, 13), True, sys.version.split()[0]
        ),
        Check("Windows OS", sys.platform == "win32", False, sys.platform),
    ]
    for name, path in (
        ("data dir writable", settings.paths.data_dir),
        ("logs dir writable", settings.paths.logs_dir),
    ):
        ok, detail = _writable(path)
        checks.append(Check(name, ok, True, detail))

    vault = SecretVault()
    for env_var, needed_by in sorted(_required_keys(settings).items()):
        source = vault.source(env_var)
        detail = f"needed by {needed_by}"
        if source:
            detail += f" — found in {source}"
        else:
            detail += " — store with 'jarvis --set-secret' or add to .env"
        checks.append(Check(env_var, source is not None, False, detail))

    if settings.voice.enabled:
        voice_id = settings.voice.tts.voice_id
        checks.append(
            Check(
                "TTS voice configured",
                bool(voice_id),
                False,
                voice_id
                or "voice.tts.voice_id is empty — pick one at play.cartesia.ai",
            )
        )

    table = Table(title=f"Jarvis doctor — profile {settings.app.profile!r}")
    table.add_column("check")
    table.add_column("status")
    table.add_column("detail", overflow="fold")
    for check in checks:
        if check.ok:
            status = "[green]ok[/green]"
        elif check.hard:
            status = "[red]FAIL[/red]"
        else:
            status = "[yellow]warn[/yellow]"
        table.add_row(check.name, status, check.detail)

    console = Console()
    console.print(table)

    hard_failures = [c for c in checks if not c.ok and c.hard]
    warnings = [c for c in checks if not c.ok and not c.hard]
    if hard_failures:
        console.print(f"[red]{len(hard_failures)} blocking issue(s).[/red]")
        return 1
    if warnings:
        console.print(
            f"[yellow]{len(warnings)} warning(s) — running degraded until resolved.[/yellow]"
        )
    else:
        console.print("[green]All checks passed.[/green]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
