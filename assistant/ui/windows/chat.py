"""The main chat window — Jarvis's primary graphical surface.

Streams the assistant's reply token-by-token via the orchestrator (same
single-threaded qasync loop, so widget updates are safe). A header shows the
live voice state; a toolbar opens the viewer panels.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from loguru import logger
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from assistant.brain.orchestrator import Orchestrator
from assistant.core.errors import JarvisError
from assistant.ui.theme import ACCENT, ASSISTANT_BUBBLE, TEXT_DIM, USER_BUBBLE
from assistant.ui.widgets.state_dot import StateDot


class ChatWindow(QMainWindow):
    def __init__(
        self, orchestrator: Orchestrator, open_panels: Callable[[], None]
    ) -> None:
        super().__init__()
        self._orchestrator = orchestrator
        self.setWindowTitle("Jarvis")
        self.resize(520, 680)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        self._dot = StateDot(diameter=14)
        self._state_label = QLabel("idle")
        self._state_label.setObjectName("dim")
        header.addWidget(self._dot)
        header.addWidget(self._state_label)
        header.addStretch()
        panels_btn = QPushButton("Panels")
        panels_btn.clicked.connect(lambda: open_panels())
        header.addWidget(panels_btn)
        root.addLayout(header)

        self._transcript = QTextEdit()
        self._transcript.setReadOnly(True)
        root.addWidget(self._transcript, stretch=1)

        input_row = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("Ask Jarvis…")
        self._input.returnPressed.connect(self._send)
        send_btn = QPushButton("Send")
        send_btn.setObjectName("primary")
        send_btn.clicked.connect(self._send)
        input_row.addWidget(self._input, stretch=1)
        input_row.addWidget(send_btn)
        root.addLayout(input_row)

        self._tasks: set[asyncio.Task[None]] = set()
        self.setCentralWidget(central)
        self._append_line("Jarvis", "Ready. How can I help?", ASSISTANT_BUBBLE)

    def set_voice_state(self, state: str) -> None:
        self._dot.set_state(state)
        self._state_label.setText(state)

    # -- messaging ------------------------------------------------------------

    def _send(self) -> None:
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        self._append_line("You", text, USER_BUBBLE)
        task = asyncio.ensure_future(self._respond(text))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _respond(self, text: str) -> None:
        self._input.setEnabled(False)
        self._begin_assistant()
        try:
            async for delta in self._orchestrator.stream_turn(text):
                self._stream(delta)
        except JarvisError as exc:
            self._stream(f"[error: {exc}]")
        except Exception:
            logger.exception("GUI turn failed")
            self._stream("[something went wrong — see the logs panel]")
        finally:
            self._input.setEnabled(True)
            self._input.setFocus()

    def _append_line(self, who: str, text: str, color: str) -> None:
        cursor = self._transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        who_color = ACCENT if who == "You" else TEXT_DIM
        cursor.insertHtml(
            f'<div style="margin:6px 0; padding:8px 12px; background:{color};'
            f'border-radius:10px;"><b style="color:{who_color}">{who}</b><br>'
            f"{_escape(text)}</div><br>"
        )
        self._scroll_to_end()

    def _begin_assistant(self) -> None:
        cursor = self._transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertHtml(
            f'<div style="margin:6px 0; padding:8px 12px; background:{ASSISTANT_BUBBLE};'
            f'border-radius:10px;"><b style="color:{TEXT_DIM}">Jarvis</b><br>'
        )
        self._scroll_to_end()

    def _stream(self, delta: str) -> None:
        cursor = self._transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(delta)
        self._scroll_to_end()

    def _scroll_to_end(self) -> None:
        bar = self._transcript.verticalScrollBar()
        bar.setValue(bar.maximum())


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
