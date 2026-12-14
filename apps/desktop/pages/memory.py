"""Memory inspection and control."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextEdit,
)

from apps.desktop.api import NovaClient
from apps.desktop.base import BasePage
from apps.desktop.widgets import Card, PageHeader


class MemoryPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader(
                "Memory",
                "Persistent context with hybrid retrieval. Credentials are rejected on write.",
            )
        )
        top = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search memory…")
        self.search_input.returnPressed.connect(self.search)
        top.addWidget(self.search_input, 1)
        search_button = QPushButton("Search")
        search_button.clicked.connect(self.search)
        top.addWidget(search_button)
        self.refresh_button = QPushButton("All memories")
        self.refresh_button.clicked.connect(self.refresh)
        top.addWidget(self.refresh_button)
        self.delete_button = QPushButton("Delete selected")
        self.delete_button.setObjectName("Danger")
        self.delete_button.clicked.connect(self.delete_selected)
        top.addWidget(self.delete_button)
        self.layout.addLayout(top)

        card = Card("Memories")
        self.list = QListWidget()
        self.list.setWordWrap(True)
        card.add(self.list)
        self.layout.addWidget(card, 1)

        add_card = Card("Add a memory")
        row = QHBoxLayout()
        self.content = QTextEdit()
        self.content.setPlaceholderText("A durable fact, preference or project note…")
        self.content.setFixedHeight(64)
        self.kind = QComboBox()
        self.kind.addItems(["fact", "preference", "project", "conversation"])
        save = QPushButton("Save")
        save.setObjectName("Primary")
        save.clicked.connect(self.add_memory)
        row.addWidget(self.content, 1)
        row.addWidget(self.kind)
        row.addWidget(save)
        add_card.add_layout(row)
        self.layout.addWidget(add_card)
        self.refresh()

    def refresh(self) -> None:
        self.call(lambda: self.client.get("/api/memory", params={"limit": 100}), self.render)

    def search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            self.refresh()
            return
        self.call(
            lambda: self.client.get("/api/memory/search", params={"q": query}),
            self.render,
        )

    def render(self, rows: list[dict[str, Any]]) -> None:
        self.list.clear()
        for row in rows:
            item = QListWidgetItem(
                f"[{row['kind']}] {row['content'][:300]}\n"
                f"source: {row.get('source') or 'user'} · {row.get('created_at', '')[:19]}"
            )
            item.setData(Qt.ItemDataRole.UserRole, row["id"])
            self.list.addItem(item)

    def add_memory(self) -> None:
        content = self.content.toPlainText().strip()
        if not content:
            return
        self.call(
            lambda: self.client.post(
                "/api/memory", {"content": content, "kind": self.kind.currentText()}
            ),
            lambda _row: (self.content.clear(), self.refresh()),
        )

    def delete_selected(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        memory_id = item.data(Qt.ItemDataRole.UserRole)
        if QMessageBox.question(self, "Delete memory", "Delete this memory?") != QMessageBox.StandardButton.Yes:
            return
        self.call(
            lambda: self.client.delete(f"/api/memory/{memory_id}"),
            lambda _result: self.refresh(),
        )
