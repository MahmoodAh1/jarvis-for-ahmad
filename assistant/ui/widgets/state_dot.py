"""A colored dot that reflects the current voice-pipeline state, with a pulse
animation while listening or speaking."""

from __future__ import annotations

from PySide6.QtCore import Property, QPropertyAnimation, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from assistant.ui.theme import STATE_COLORS


class StateDot(QWidget):
    def __init__(self, diameter: int = 16, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._diameter = diameter
        self._state = "idle"
        self._pulse = 1.0
        self.setFixedSize(diameter + 8, diameter + 8)
        self._anim = QPropertyAnimation(self, b"pulse")
        self._anim.setDuration(900)
        self._anim.setStartValue(0.55)
        self._anim.setEndValue(1.0)
        self._anim.setLoopCount(-1)

    def set_state(self, state: str) -> None:
        self._state = state
        if state in ("listening", "speaking"):
            self._anim.start()
        else:
            self._anim.stop()
            self._pulse = 1.0
        self.update()

    def get_pulse(self) -> float:
        return self._pulse

    def set_pulse(self, value: float) -> None:
        self._pulse = value
        self.update()

    pulse = Property(float, get_pulse, set_pulse)

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(STATE_COLORS.get(self._state, STATE_COLORS["idle"]))
        color.setAlphaF(self._pulse)
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        margin = 4
        painter.drawEllipse(margin, margin, self._diameter, self._diameter)
