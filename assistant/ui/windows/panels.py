"""Tabbed viewer window: Memory, Plugins, Logs, and Status.

Read-only views onto the running system. Memory/Plugins/Status refresh on
demand; Logs stream live from the bridge's Loguru sink.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from assistant.llm.usage import UsageTracker

if TYPE_CHECKING:
    from assistant.memory.manager import MemoryManager
    from assistant.plugins.manager import PluginManager
    from assistant.ui.bridge import UiBridge

_MAX_LOG_BLOCKS = 500


class PanelsWindow(QWidget):
    def __init__(
        self,
        bridge: UiBridge,
        usage: UsageTracker,
        memory: MemoryManager | None,
        plugins: PluginManager | None,
    ) -> None:
        super().__init__()
        self._usage = usage
        self._memory = memory
        self._plugins = plugins
        self.setWindowTitle("Jarvis — Panels")
        self.resize(560, 620)

        tabs = QTabWidget()
        tabs.addTab(self._memory_tab(), "Memory")
        tabs.addTab(self._plugins_tab(), "Plugins")
        tabs.addTab(self._logs_tab(bridge), "Logs")
        tabs.addTab(self._status_tab(), "Status")

        layout = QVBoxLayout(self)
        layout.addWidget(tabs)

    def _tab_with_refresh(self, refresh) -> tuple[QWidget, QListWidget]:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        listing = QListWidget()
        button = QPushButton("Refresh")
        button.clicked.connect(lambda: asyncio.ensure_future(refresh(listing)))
        layout.addWidget(listing)
        layout.addWidget(button)
        return widget, listing

    def _memory_tab(self) -> QWidget:
        async def refresh(listing: QListWidget) -> None:
            listing.clear()
            if self._memory is None:
                listing.addItem("Memory is disabled.")
                return
            records = await self._memory.list_recent(50)
            if not records:
                listing.addItem("No memories yet.")
            for record in records:
                listing.addItem(
                    f"[{record.type.value}] (imp {record.importance}) {record.content}"
                )

        widget, _ = self._tab_with_refresh(refresh)
        return widget

    def _plugins_tab(self) -> QWidget:
        async def refresh(listing: QListWidget) -> None:
            listing.clear()
            if self._plugins is None:
                listing.addItem("Plugins are disabled.")
                return
            for plugin in self._plugins.statuses():
                detail = f" — {plugin.detail}" if plugin.detail else ""
                listing.addItem(
                    f"{plugin.state.value:<10} {plugin.name} v{plugin.version}{detail}"
                )

        widget, _ = self._tab_with_refresh(refresh)
        return widget

    def _logs_tab(self, bridge: UiBridge) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setMaximumBlockCount(_MAX_LOG_BLOCKS)
        bridge.log_line.connect(view.appendPlainText)
        layout.addWidget(view)
        return widget

    def _status_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        label = QLabel()
        label.setWordWrap(True)
        refresh_btn = QPushButton("Refresh")

        async def refresh() -> None:
            summary = self._usage.today()
            mem_count = "n/a"
            if self._memory is not None:
                mem_count = str(len(await self._memory.list_recent(1000)))
            plugin_count = len(self._plugins.statuses()) if self._plugins else 0
            label.setText(
                f"LLM calls today: {summary.calls}\n"
                f"Tokens: {summary.input_tokens} in / {summary.output_tokens} out\n"
                f"Estimated cost: ${summary.cost_usd:.4f}\n"
                f"Active memories: {mem_count}\n"
                f"Plugins loaded: {plugin_count}"
            )

        refresh_btn.clicked.connect(lambda: asyncio.ensure_future(refresh()))
        row = QHBoxLayout()
        row.addWidget(refresh_btn)
        row.addStretch()
        layout.addWidget(label)
        layout.addLayout(row)
        layout.addStretch()
        return widget
