"""Floating always-on-top assistant bubble.

Frameless, translucent, draggable. Shows the voice state as a colored dot;
single click toggles the chat window, right-click offers Quit.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction, QColor, QMouseEvent, QPainter
from PySide6.QtWidgets import QMenu, QWidget

from assistant.ui.theme import BORDER, PANEL
from assistant.ui.widgets.state_dot import StateDot


class Bubble(QWidget):
    def __init__(
        self, on_toggle_chat: Callable[[], None], on_quit: Callable[[], None]
    ) -> None:
        super().__init__()
        self._on_toggle_chat = on_toggle_chat
        self._on_quit = on_quit
        self._drag_offset: QPoint | None = None
        self._moved = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(56, 56)

        self._dot = StateDot(diameter=18, parent=self)
        self._dot.move(19, 19)

    def set_voice_state(self, state: str) -> None:
        self._dot.set_state(state)

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(PANEL))
        painter.setPen(QColor(BORDER))
        painter.drawEllipse(2, 2, 52, 52)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            self._moved = False

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            self._moved = True

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._moved:
            self._on_toggle_chat()
        self._drag_offset = None

    def contextMenuEvent(self, event: object) -> None:
        menu = QMenu(self)
        toggle = QAction("Show / hide chat", self)
        toggle.triggered.connect(lambda: self._on_toggle_chat())
        quit_action = QAction("Quit Jarvis", self)
        quit_action.triggered.connect(lambda: self._on_quit())
        menu.addAction(toggle)
        menu.addSeparator()
        menu.addAction(quit_action)
        menu.exec(event.globalPos())  # type: ignore[attr-defined]
