"""NOVA desktop application entry point."""

from __future__ import annotations

import sys
from typing import Any

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.api import NovaClient
from apps.desktop.pages.activity import ActivityPage
from apps.desktop.pages.chat import AgentsPage, AssistantPage, CodingPage
from apps.desktop.pages.files import FilesPage
from apps.desktop.pages.home import HomePage
from apps.desktop.pages.memory import MemoryPage
from apps.desktop.pages.research import ResearchPage
from apps.desktop.pages.settings import SettingsPage
from apps.desktop.pages.system import SystemPage
from apps.desktop.pages.workflows import WorkflowsPage
from apps.desktop.theme import STYLESHEET
from apps.desktop.widgets import Pill


class HealthThread(QThread):
    result = Signal(bool)

    def __init__(self, client: NovaClient, parent: Any = None) -> None:
        super().__init__(parent)
        self.client = client

    def run(self) -> None:  # pragma: no cover - network
        self.result.emit(self.client.healthy())


class MainWindow(QMainWindow):
    NAV = [
        ("home", "Home"),
        ("assistant", "Assistant"),
        ("coding", "Coding Agent"),
        ("agents", "Agents"),
        ("automations", "Automations"),
        ("builder", "Workflow Builder"),
        ("files", "File Manager"),
        ("research", "Web Research"),
        ("memory", "Memory"),
        ("activity", "Activity"),
        ("system", "System Monitor"),
        ("settings", "Settings"),
    ]

    def __init__(self, client: NovaClient | None = None) -> None:
        super().__init__()
        self.client = client or NovaClient()
        self.setWindowTitle("QUADTON NOVA")
        self.resize(1380, 880)
        self.setMinimumSize(QSize(1080, 700))

        root = QWidget()
        root.setObjectName("Root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(224)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(16, 20, 16, 16)
        side_layout.setSpacing(4)

        brand = QLabel("QUADTON")
        brand.setObjectName("BrandMark")
        sub = QLabel("NOVA")
        sub.setObjectName("BrandSub")
        side_layout.addWidget(brand)
        side_layout.addWidget(sub)
        side_layout.addSpacing(16)

        self.nav_buttons: dict[str, QPushButton] = {}
        for key, label in self.NAV:
            button = QPushButton(label)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, target=key: self.show_page(target))
            side_layout.addWidget(button)
            self.nav_buttons[key] = button

        side_layout.addStretch(1)
        self.status_pill = Pill("connecting", "warn")
        side_layout.addWidget(self.status_pill)
        self.stop_button = QPushButton("Emergency stop")
        self.stop_button.setObjectName("Danger")
        self.stop_button.clicked.connect(self.emergency_stop)
        side_layout.addWidget(self.stop_button)
        layout.addWidget(sidebar)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.pages: dict[str, QWidget] = {}
        self.pages["home"] = HomePage(self.client, self)
        self.pages["assistant"] = AssistantPage(self.client, self)
        self.pages["coding"] = CodingPage(self.client, self)
        self.pages["agents"] = AgentsPage(self.client, self)
        workflows = WorkflowsPage(self.client, self)
        self.pages["automations"] = workflows
        self.pages["builder"] = workflows
        self.pages["files"] = FilesPage(self.client, self)
        self.pages["research"] = ResearchPage(self.client, self)
        self.pages["memory"] = MemoryPage(self.client, self)
        self.pages["activity"] = ActivityPage(self.client, self)
        self.pages["system"] = SystemPage(self.client, self)
        self.pages["settings"] = SettingsPage(self.client, self)
        for page in dict.fromkeys(self.pages.values()):
            self.stack.addWidget(page)

        self.show_page("home")
        self.health_timer = QTimer(self)
        self.health_timer.timeout.connect(self.check_health)
        self.health_timer.start(15000)
        self._health_thread: HealthThread | None = None
        self.check_health()

    def show_page(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        for name, button in self.nav_buttons.items():
            button.setChecked(name == key)
        if key == "builder" and isinstance(page, WorkflowsPage):
            page.set_builder_tab()
        if key == "assistant" and isinstance(page, AssistantPage):
            page.focus_input()
        refresh = getattr(page, "refresh", None)
        if callable(refresh) and key in ("home", "automations", "activity"):
            refresh()

    def check_health(self) -> None:
        if self._health_thread is not None and self._health_thread.isRunning():
            return
        thread = HealthThread(self.client, self)
        thread.result.connect(self.update_health)
        self._health_thread = thread
        thread.start()

    def update_health(self, ok: bool) -> None:
        if ok:
            self.status_pill.setText("API online")
            self.status_pill.setStyleSheet("color: #3ecf8e;")
        else:
            self.status_pill.setText("API offline")
            self.status_pill.setStyleSheet("color: #ef6b6b;")

    def emergency_stop(self) -> None:
        if (
            QMessageBox.question(
                self,
                "Emergency stop",
                "Cancel all running tasks and reject pending approvals?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            result = self.client.post("/api/emergency-stop")
            QMessageBox.information(
                self, "NOVA", f"Stopped {result.get('tasks_stopped', 0)} task(s)."
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "NOVA", f"Emergency stop failed: {exc}")


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("QUADTON NOVA")
    app.setApplicationDisplayName("QUADTON NOVA")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
