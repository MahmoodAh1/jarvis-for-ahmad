"""GUI assembly and the qasync run loop.

In GUI mode the kernel runs on a qasync event loop (Qt and asyncio share one
thread), so bus handlers can touch widgets directly. The GUI is a *surface*,
not a kernel component: it starts the kernel, shows its windows, then awaits
shutdown. Confirmation prompts are served by a modal dialog.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from loguru import logger

from assistant.ui.bridge import UiBridge
from assistant.ui.theme import apply_theme
from assistant.ui.windows.bubble import Bubble
from assistant.ui.windows.chat import ChatWindow
from assistant.ui.windows.panels import PanelsWindow

if TYPE_CHECKING:
    from assistant.core.kernel import Kernel
    from assistant.llm.usage import UsageTracker
    from assistant.memory.manager import MemoryManager
    from assistant.plugins.manager import PluginManager
    from assistant.security.confirmations import ConfirmationService


class JarvisGUI:
    """Owns the windows and the bridge; wires the confirmation dialog."""

    def __init__(
        self,
        kernel: Kernel,
        orchestrator: object,
        usage: UsageTracker,
        *,
        memory: MemoryManager | None,
        plugins: PluginManager | None,
        confirmations: ConfirmationService | None,
    ) -> None:
        self._kernel = kernel
        self._bridge = UiBridge(kernel.bus)
        self._chat = ChatWindow(orchestrator, self._open_panels)  # type: ignore[arg-type]
        self._bubble = Bubble(self._toggle_chat, self._quit)
        self._panels = PanelsWindow(self._bridge, usage, memory, plugins)

        self._bridge.voice_state.connect(self._chat.set_voice_state)
        self._bridge.voice_state.connect(self._bubble.set_voice_state)
        if confirmations is not None:
            confirmations.register_prompt(self._confirm)

    def show(self) -> None:
        self._bubble.move(120, 120)
        self._bubble.show()
        self._chat.show()

    def _toggle_chat(self) -> None:
        self._chat.setVisible(not self._chat.isVisible())
        if self._chat.isVisible():
            self._chat.raise_()
            self._chat.activateWindow()

    def _open_panels(self) -> None:
        self._panels.show()
        self._panels.raise_()

    def _quit(self) -> None:
        self._kernel.request_shutdown("gui quit")

    async def _confirm(self, description: str) -> bool:
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox(self._chat)
        box.setWindowTitle("Jarvis needs your confirmation")
        box.setText(description)
        box.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        box.finished.connect(
            lambda result: future.set_result(result == QMessageBox.StandardButton.Yes)
        )
        box.open()
        return await future

    def close(self) -> None:
        self._bridge.close()
        for window in (self._chat, self._bubble, self._panels):
            window.close()


def run_gui(
    kernel: Kernel,
    orchestrator: object,
    usage: UsageTracker,
    *,
    memory: MemoryManager | None,
    plugins: PluginManager | None,
    confirmations: ConfirmationService | None,
) -> int:
    import qasync
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    # The bubble persists after the chat window is closed, so don't quit when
    # the last window closes — Jarvis exits only via an explicit shutdown.
    app.setQuitOnLastWindowClosed(False)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    app.aboutToQuit.connect(lambda: kernel.request_shutdown("app quit"))

    async def serve() -> None:
        await kernel.start()
        gui = JarvisGUI(
            kernel,
            orchestrator,
            usage,
            memory=memory,
            plugins=plugins,
            confirmations=confirmations,
        )
        gui.show()
        logger.success("GUI ready")
        try:
            await kernel.wait_closed()
        finally:
            gui.close()
            await kernel.shutdown()

    with loop:
        loop.run_until_complete(serve())
    return 0
