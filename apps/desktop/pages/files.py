"""File manager: browse, preview, organize, duplicates, undo."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QWidget,
)

from apps.desktop.api import NovaClient
from apps.desktop.base import BasePage
from apps.desktop.widgets import Card, PageHeader


class FilesPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader("File Manager", "Browse, inspect and organize files inside the allowed roots.")
        )
        self.current = str(Path.home())

        top = QHBoxLayout()
        self.path_input = QLineEdit(self.current)
        self.path_input.returnPressed.connect(self.open_path)
        top.addWidget(self.path_input, 1)
        for label, callback in (
            ("Open", self.open_path),
            ("Home", lambda: self.open_path(str(Path.home()))),
            ("Up", self.go_up),
            ("Recent", self.load_recent),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            top.addWidget(button)
        self.layout.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        table_card = Card("Entries")
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Name", "Size", "Modified"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.cellDoubleClicked.connect(self.open_row)
        table_card.add(self.table)
        preview_card = Card("Preview")
        self.preview = QTextBrowser()
        preview_card.add(self.preview)
        splitter.addWidget(table_card)
        splitter.addWidget(preview_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        self.layout.addWidget(splitter, 1)

        actions = QWidget()
        row = QHBoxLayout(actions)
        row.setContentsMargins(0, 0, 0, 0)
        for label, callback in (
            ("Plan organization", self.preview_organize),
            ("Apply organization", self.apply_organize),
            ("Find duplicates", self.find_duplicates),
            ("Undo last organization", self.undo),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        self.layout.addWidget(actions)
        self.open_path(self.current)

    def open_path(self, path: str | None = None) -> None:
        target = path or self.path_input.text().strip()
        self.call(
            lambda: self.client.get("/api/files", params={"path": target}),
            self.render_listing,
        )

    def go_up(self) -> None:
        parent = str(Path(self.current).parent)
        self.open_path(parent)

    def load_recent(self) -> None:
        self.call(lambda: self.client.get("/api/files/recent"), self.render_recent)

    def render_listing(self, payload: dict[str, Any]) -> None:
        self.current = payload["path"]
        self.path_input.setText(self.current)
        entries = payload.get("entries", [])
        self.table.setRowCount(len(entries))
        for index, entry in enumerate(entries):
            name = entry["name"] + ("/" if entry.get("is_dir") else "")
            self.table.setItem(index, 0, QTableWidgetItem(name))
            self.table.setItem(
                index,
                1,
                QTableWidgetItem("" if entry.get("is_dir") else _size(entry.get("size", 0))),
            )
            modified = entry.get("modified")
            stamp = (
                datetime.fromtimestamp(modified).strftime("%Y-%m-%d %H:%M")
                if isinstance(modified, (int, float))
                else ""
            )
            self.table.setItem(index, 2, QTableWidgetItem(stamp))
            item = self.table.item(index, 0)
            item.setData(Qt.ItemDataRole.UserRole, entry)
        self.preview.setPlainText(f"{len(entries)} entries in {self.current}")

    def open_row(self, row: int, _column: int) -> None:
        entry = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if not entry:
            return
        if entry.get("is_dir"):
            self.open_path(entry["path"])
        else:
            self.call(
                lambda: self.client.get("/api/files/read", params={"path": entry["path"]}),
                lambda payload: self.preview.setPlainText(payload.get("text", "")[:200_000]),
            )

    def render_recent(self, rows: list[dict[str, Any]]) -> None:
        self.table.setRowCount(len(rows))
        for index, entry in enumerate(rows):
            self.table.setItem(index, 0, QTableWidgetItem(entry["path"]))
            self.table.setItem(index, 1, QTableWidgetItem(_size(entry.get("size", 0))))
            self.table.setItem(index, 2, QTableWidgetItem(str(entry.get("modified", ""))[:19]))

    def preview_organize(self) -> None:
        self.call(
            lambda: self.client.post(
                "/api/files/organize/preview", {"directory": self.current, "apply": False}
            ),
            lambda payload: self.preview.setPlainText(payload.get("summary", "")),
        )

    def apply_organize(self) -> None:
        if (
            QMessageBox.question(
                self,
                "Organize files",
                f"Move files in {self.current} into typed folders? This can be undone.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.call(
            lambda: self.client.post(
                "/api/files/organize/apply",
                {"directory": self.current, "apply": True, "confirmed": True},
            ),
            self.after_organize,
        )

    def after_organize(self, payload: dict[str, Any]) -> None:
        moved = len(payload.get("operations", []))
        self.preview.setPlainText(f"Moved {moved} file(s).\n\n{payload.get('summary', '')}")
        self.open_path(self.current)

    def find_duplicates(self) -> None:
        self.call(
            lambda: self.client.post("/api/files/duplicates", {"directory": self.current}),
            self.render_duplicates,
        )

    def render_duplicates(self, payload: dict[str, Any]) -> None:
        lines = [f"{payload.get('reclaimable', 0)} bytes reclaimable", ""]
        for group in payload.get("groups", []):
            lines.append(f"{len(group)} identical files ({group[0]['size']} bytes):")
            lines.extend(f"    {item['path']}" for item in group)
        self.preview.setPlainText("\n".join(lines) or "No duplicates found.")

    def undo(self) -> None:
        self.call(
            lambda: self.client.post("/api/files/undo"),
            lambda payload: self.preview.setPlainText(
                f"Restored {payload.get('restored', 0)}, skipped {payload.get('skipped', 0)}."
            ),
        )


def _size(value: int) -> str:
    if value < 1024:
        return f"{value} B"
    if value < 1024 * 1024:
        return f"{value / 1024:.1f} KB"
    if value < 1024**3:
        return f"{value / 1024**2:.1f} MB"
    return f"{value / 1024**3:.2f} GB"
