"""Activity and audit trail."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.api import NovaClient
from apps.desktop.base import BasePage
from apps.desktop.widgets import Card, PageHeader


class ActivityPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader("Activity", "Every tool decision, approval and task is recorded.")
        )
        tabs = QTabWidget()
        tabs.addTab(self.build_tasks_tab(), "Tasks")
        tabs.addTab(self.build_audit_tab(), "Audit log")
        self.layout.addWidget(tabs, 1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        self.layout.addWidget(refresh)
        self.refresh()

    def build_tasks_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        card = Card("Recent tasks")
        self.tasks = QTableWidget(0, 4)
        self.tasks.setHorizontalHeaderLabels(["Created", "Status", "Intent", "Title"])
        self.tasks.horizontalHeader().setStretchLastSection(True)
        card.add(self.tasks)
        layout.addWidget(card)
        return widget

    def build_audit_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        card = Card("Audit log")
        self.audit = QTableWidget(0, 5)
        self.audit.setHorizontalHeaderLabels(["Time", "Action", "Actor", "Decision", "Target"])
        self.audit.horizontalHeader().setStretchLastSection(True)
        card.add(self.audit)
        layout.addWidget(card)
        return widget

    def refresh(self) -> None:
        self.call(lambda: self.client.get("/api/tasks", params={"limit": 50}), self.render_tasks)
        self.call(lambda: self.client.get("/api/audit", params={"limit": 100}), self.render_audit)

    def render_tasks(self, rows: list[dict[str, Any]]) -> None:
        self.tasks.setRowCount(len(rows))
        for index, row in enumerate(rows):
            self.tasks.setItem(index, 0, QTableWidgetItem(str(row.get("created_at", ""))[:19]))
            self.tasks.setItem(index, 1, QTableWidgetItem(row.get("status", "")))
            self.tasks.setItem(index, 2, QTableWidgetItem(row.get("intent", "")))
            self.tasks.setItem(index, 3, QTableWidgetItem(row.get("title", "")))

    def render_audit(self, rows: list[dict[str, Any]]) -> None:
        self.audit.setRowCount(len(rows))
        for index, row in enumerate(rows):
            self.audit.setItem(index, 0, QTableWidgetItem(str(row.get("created_at", ""))[:19]))
            self.audit.setItem(index, 1, QTableWidgetItem(row.get("action", "")))
            self.audit.setItem(index, 2, QTableWidgetItem(row.get("actor", "")))
            self.audit.setItem(index, 3, QTableWidgetItem(row.get("decision", "")))
            self.audit.setItem(index, 4, QTableWidgetItem(row.get("target", "")))
