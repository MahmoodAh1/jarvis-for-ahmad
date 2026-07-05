"""GUI widgets — construct under Qt's offscreen platform (no display needed)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from assistant.ui.theme import STATE_COLORS, STYLESHEET
from assistant.ui.widgets.state_dot import StateDot
from assistant.ui.windows.bubble import Bubble


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_state_colors_cover_all_voice_states() -> None:
    assert set(STATE_COLORS) == {"idle", "listening", "thinking", "speaking"}
    assert "background-color" in STYLESHEET


def test_state_dot_tracks_state(qapp) -> None:
    dot = StateDot()
    dot.set_state("listening")
    assert dot._state == "listening"
    dot.set_state("idle")
    assert dot._state == "idle"


def test_bubble_constructs_and_updates(qapp) -> None:
    toggled: list[bool] = []
    bubble = Bubble(lambda: toggled.append(True), lambda: None)
    bubble.set_voice_state("thinking")
    assert bubble.size().width() == 56
