"""Dark, glassy Qt theme (colors + stylesheet)."""

from __future__ import annotations

# Color tokens (single source of truth for widgets that paint themselves).
BG = "#0f1117"
BG_ELEVATED = "#171a22"
PANEL = "#1c2029"
BORDER = "#2a2f3a"
TEXT = "#e6e8ec"
TEXT_DIM = "#8b90a0"
ACCENT = "#5b8cff"
USER_BUBBLE = "#243044"
ASSISTANT_BUBBLE = "#1c2029"

# Voice-state colors, shared by the bubble and the chat header.
STATE_COLORS = {
    "idle": "#5a6072",
    "listening": "#3ecf8e",
    "thinking": "#f0b429",
    "speaking": "#5b8cff",
}

STYLESHEET = f"""
* {{
    color: {TEXT};
    font-family: 'Segoe UI', sans-serif;
    font-size: 14px;
}}
QWidget {{ background-color: {BG}; }}
QMainWindow, QDialog {{ background-color: {BG}; }}

QTextEdit, QPlainTextEdit, QListWidget {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px;
}}
QLineEdit {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER};
    border-radius: 18px;
    padding: 9px 14px;
}}
QLineEdit:focus {{ border: 1px solid {ACCENT}; }}

QPushButton {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 14px;
}}
QPushButton:hover {{ background-color: {BG_ELEVATED}; border-color: {ACCENT}; }}
QPushButton:pressed {{ background-color: {ACCENT}; }}
QPushButton#primary {{ background-color: {ACCENT}; border: none; }}
QPushButton#primary:hover {{ background-color: #6f9cff; }}

QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 10px; }}
QTabBar::tab {{
    background: {BG}; padding: 8px 16px; border-top-left-radius: 8px;
    border-top-right-radius: 8px; color: {TEXT_DIM};
}}
QTabBar::tab:selected {{ background: {PANEL}; color: {TEXT}; }}

QLabel#dim {{ color: {TEXT_DIM}; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; border-radius: 5px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
"""


def apply_theme(app: object) -> None:
    app.setStyleSheet(STYLESHEET)  # type: ignore[attr-defined]
