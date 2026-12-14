"""Home dashboard."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
)

from apps.desktop.api import NovaClient
from apps.desktop.base import BasePage
from apps.desktop.widgets import Card, PageHeader, StatCard


class HomePage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader("Home", "Your local AI operating environment. Everything runs on this machine.")
        )

        self.banner = QLabel("")
        self.banner.setObjectName("ErrorText")
        self.banner.setWordWrap(True)
        self.banner.hide()
        self.layout.addWidget(self.banner)

        stats = QHBoxLayout()
        self.health_card = StatCard("System health", "…", "checking")
        self.tasks_card = StatCard("Active tasks", "0", "nothing running")
        self.tools_card = StatCard("Tools", "…", "available to agents")
        self.providers_card = StatCard("Providers", "…", "configured")
        for card in (self.health_card, self.tasks_card, self.tools_card, self.providers_card):
            stats.addWidget(card)
        self.layout.addLayout(stats)

        actions = Card("Quick actions")
        row = QHBoxLayout()
        for label, key in (
            ("Ask NOVA", "assistant"),
            ("Start coding", "coding"),
            ("Organize files", "files"),
            ("Research", "research"),
            ("Build workflow", "builder"),
            ("System check", "system"),
        ):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, target=key: self.navigate(target))
            row.addWidget(button)
        actions.add_layout(row)
        self.layout.addWidget(actions)

        columns = QGridLayout()
        recent = Card("Recent conversations")
        self.recent_list = QListWidget()
        recent.add(self.recent_list)
        columns.addWidget(recent, 0, 0)

        tasks = Card("Recent tasks")
        self.tasks_list = QListWidget()
        tasks.add(self.tasks_list)
        columns.addWidget(tasks, 0, 1)

        activity = Card("Recent activity")
        self.activity_list = QListWidget()
        activity.add(self.activity_list)
        columns.addWidget(activity, 1, 0, 1, 2)
        self.layout.addLayout(columns, 1)

        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        self.layout.addWidget(refresh, alignment=__import__("PySide6").QtCore.Qt.AlignmentFlag.AlignRight)
        self.refresh()

    def refresh(self) -> None:
        self.call(self.client.home_snapshot, self.render)

    def render(self, snapshot: dict[str, Any]) -> None:
        system = snapshot.get("system") or {}
        health = system.get("health", "unknown")
        self.health_card.set_value(health.upper(), system.get("summary", "")[:120])
        tasks = snapshot.get("tasks", [])
        active = [t for t in tasks if t.get("status") == "running"]
        self.tasks_card.set_value(str(len(active)), f"{len(tasks)} recent tasks")
        tools = snapshot.get("tools", [])
        self.tools_card.set_value(str(len(tools)), "registered tools")
        providers = snapshot.get("providers", {})
        configured = [p for p in providers.get("providers", []) if p.get("enabled") and p.get("has_key")]
        self.providers_card.set_value(str(len(configured)), "with keys configured")
        if providers.get("resolve_error"):
            self.banner.setText(
                "No AI provider is ready. Add an API key in Settings, then restart NOVA. "
                f"({providers['resolve_error']})"
            )
            self.banner.show()
        else:
            self.banner.hide()

        self.recent_list.clear()
        for conversation in snapshot.get("conversations", [])[:8]:
            self.recent_list.addItem(
                QListWidgetItem(f"{conversation['title']}\n{conversation.get('preview', '')[:90]}")
            )
        self.tasks_list.clear()
        for task in tasks[:8]:
            item = QListWidgetItem(f"[{task['status']}] {task['title']}")
            self.tasks_list.addItem(item)
        self.activity_list.clear()
        for event in snapshot.get("events", [])[-12:]:
            self.activity_list.addItem(QListWidgetItem(event.get("type", "")))
