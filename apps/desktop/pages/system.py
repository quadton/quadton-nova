"""System monitor and platform capabilities."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
)

from apps.desktop.api import NovaClient
from apps.desktop.base import BasePage
from apps.desktop.widgets import Card, PageHeader, StatCard


class SystemPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader("System", "Resource usage, processes and what automation is available here.")
        )
        cards = QHBoxLayout()
        self.cpu = StatCard("CPU", "…")
        self.ram = StatCard("Memory", "…")
        self.disk = StatCard("Disk", "…")
        self.uptime = StatCard("Uptime", "…")
        for card in (self.cpu, self.ram, self.disk, self.uptime):
            cards.addWidget(card)
        self.layout.addLayout(cards)

        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.summary.setObjectName("Muted")
        self.layout.addWidget(self.summary)

        process_card = Card("Top processes")
        self.processes = QTableWidget(0, 4)
        self.processes.setHorizontalHeaderLabels(["PID", "Name", "CPU %", "Memory MB"])
        self.processes.horizontalHeader().setStretchLastSection(True)
        process_card.add(self.processes)
        self.layout.addWidget(process_card, 1)

        capability_card = Card("Platform capabilities")
        self.capabilities = QTextBrowser()
        self.capabilities.setFixedHeight(150)
        capability_card.add(self.capabilities)
        self.layout.addWidget(capability_card)

        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        self.layout.addWidget(refresh)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(15000)
        self.refresh()

    def refresh(self) -> None:
        self.call(lambda: self.client.get("/api/system"), self.render_system)
        self.call(
            lambda: self.client.get("/api/system/processes", params={"limit": 15}),
            self.render_processes,
        )
        self.call(lambda: self.client.get("/api/system/capabilities"), self.render_capabilities)

    def render_system(self, data: dict[str, Any]) -> None:
        self.cpu.set_value(f"{data['cpu']['percent']:.0f}%", f"{data['cpu']['cores']} cores")
        self.ram.set_value(
            f"{data['memory']['percent']:.0f}%",
            f"{data['memory']['used_mb']:.0f} / {data['memory']['total_mb']:.0f} MB",
        )
        disk = data.get("disk") or {}
        self.disk.set_value(
            f"{disk.get('percent', 0):.0f}%",
            f"{disk.get('used_gb', 0):.1f} / {disk.get('total_gb', 0):.1f} GB",
        )
        hours = data.get("uptime_seconds", 0) / 3600
        self.uptime.set_value(f"{hours:.1f} h", data.get("platform", {}).get("system", ""))
        self.summary.setText(data.get("summary", ""))

    def render_processes(self, rows: list[dict[str, Any]]) -> None:
        self.processes.setRowCount(len(rows))
        for index, row in enumerate(rows):
            self.processes.setItem(index, 0, QTableWidgetItem(str(row["pid"])))
            self.processes.setItem(index, 1, QTableWidgetItem(row["name"]))
            self.processes.setItem(index, 2, QTableWidgetItem(str(row["cpu"])))
            self.processes.setItem(index, 3, QTableWidgetItem(str(row["memory_mb"])))

    def render_capabilities(self, data: dict[str, Any]) -> None:
        automation = data.get("automation", {})
        lines = [f"Backend: {automation.get('backend')} ({automation.get('display_server')})"]
        for key, value in automation.items():
            if isinstance(value, bool):
                lines.append(f"  {key}: {'yes' if value else 'no'}")
        for note in automation.get("notes", []):
            lines.append(f"  note: {note}")
        voice = data.get("voice", {})
        lines.append(f"Voice: enabled={voice.get('enabled')} stt={voice.get('stt')} tts={voice.get('tts')}")
        lines.append(f"Permission mode: {data.get('permission_mode')}")
        self.capabilities.setPlainText("\n".join(lines))
