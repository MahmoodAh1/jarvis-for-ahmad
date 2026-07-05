"""Application lifecycle: ordered startup, graceful shutdown, crash containment.

The kernel owns the event bus and the DI container, starts registered
components in order, and stops them in reverse. A ``system.shutdown`` event,
``request_shutdown()``, or Ctrl+C (via the caller) all funnel into the same
graceful path; an optional watchdog force-exits if shutdown ever hangs.
"""

from __future__ import annotations

import asyncio
import os

from loguru import logger

from assistant.config.settings import AppSettings
from assistant.core.container import Container
from assistant.core.errors import KernelError
from assistant.core.events.bus import EventBus
from assistant.core.events.middleware import DebugLoggingMiddleware
from assistant.core.events.system import ReadyEvent
from assistant.core.events.topics import SYSTEM_SHUTDOWN
from assistant.core.interfaces import Component
from assistant.models.events import Event
from assistant.utils.aio import spawn
from assistant.utils.crash import asyncio_exception_handler


class Kernel:
    def __init__(
        self,
        settings: AppSettings,
        *,
        stop_grace_s: float = 5.0,
        hard_exit_after_s: float | None = None,
    ) -> None:
        self.settings = settings
        self.bus = EventBus(middleware=[DebugLoggingMiddleware()])
        self.container = Container()
        self.container.register(AppSettings, settings)
        self.container.register(EventBus, self.bus)
        self._components: list[Component] = []
        self._started: list[Component] = []
        self._stop_grace_s = stop_grace_s
        self._hard_exit_after_s = hard_exit_after_s
        self._shutdown_requested = asyncio.Event()
        self._shutdown_reason = "unknown"
        self._stopped = False

    def add_component(self, component: Component) -> None:
        """Register a component; startup order = registration order."""
        if self._started:
            raise KernelError("components must be added before start()")
        self._components.append(component)

    def request_shutdown(self, reason: str) -> None:
        self._shutdown_reason = reason
        self._shutdown_requested.set()

    async def start(self) -> None:
        """Start all components in order; on failure, roll back and raise."""
        asyncio.get_running_loop().set_exception_handler(asyncio_exception_handler)
        self.bus.subscribe(SYSTEM_SHUTDOWN, self._on_shutdown_event, name="kernel")
        for component in self._components:
            logger.info("Starting component {!r}", component.name)
            try:
                await component.start()
            except Exception as exc:
                logger.error("Component {!r} failed to start: {}", component.name, exc)
                await self._stop_components()
                await self.bus.stop()
                raise KernelError(
                    f"component {component.name!r} failed to start"
                ) from exc
            self._started.append(component)
        await self.bus.publish(ReadyEvent(source="kernel"))
        logger.success("Kernel ready ({} components)", len(self._started))

    async def run(self) -> None:
        """Start, then idle until shutdown is requested; always shuts down cleanly."""
        await self.start()
        try:
            await self._shutdown_requested.wait()
        finally:
            await self.shutdown(self._shutdown_reason)

    async def wait_closed(self) -> str:
        """Block until shutdown is requested; returns the reason.

        For surfaces (e.g. the GUI) that call ``start()`` themselves, show their
        windows, then await this before calling ``shutdown()``.
        """
        await self._shutdown_requested.wait()
        return self._shutdown_reason

    async def shutdown(self, reason: str = "requested") -> None:
        """Stop components in reverse order, then the bus. Idempotent."""
        if self._stopped:
            return
        self._stopped = True
        logger.info("Shutting down ({})", reason)
        watchdog: asyncio.Task[None] | None = None
        if self._hard_exit_after_s is not None:
            watchdog = spawn(
                self._watchdog(self._hard_exit_after_s), name="kernel-watchdog"
            )
        await self._stop_components()
        await self.bus.stop()
        if watchdog is not None:
            watchdog.cancel()
        logger.success("Shutdown complete")

    async def _stop_components(self) -> None:
        for component in reversed(self._started):
            # Components with slow-but-bounded shutdown work (e.g. memory
            # flushing a final extraction) may declare their own grace.
            grace = getattr(component, "stop_grace_s", None) or self._stop_grace_s
            logger.info("Stopping component {!r}", component.name)
            try:
                await asyncio.wait_for(component.stop(), timeout=grace)
            except TimeoutError:
                logger.error(
                    "Component {!r} did not stop within {}s — continuing",
                    component.name,
                    grace,
                )
            except Exception:
                logger.exception("Component {!r} raised during stop", component.name)
        self._started.clear()

    async def _on_shutdown_event(self, event: Event) -> None:
        reason = getattr(event, "reason", "system.shutdown event")
        self.request_shutdown(str(reason))

    async def _watchdog(self, limit_s: float) -> None:
        await asyncio.sleep(limit_s)
        logger.critical("Shutdown hung for {}s — forcing exit", limit_s)
        os._exit(70)
