"""Settings: providers, permissions, voice and environment."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
)

from apps.desktop.api import NovaClient
from apps.desktop.base import BasePage
from apps.desktop.widgets import Card, PageHeader


class SettingsPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader("Settings", "Provider keys come from environment variables, never from this UI.")
        )

        provider_card = Card("AI providers")
        self.providers = QTableWidget(0, 5)
        self.providers.setHorizontalHeaderLabels(["Provider", "Enabled", "Key", "Models", "Requests"])
        self.providers.horizontalHeader().setStretchLastSection(True)
        provider_card.add(self.providers)
        provider_controls = QHBoxLayout()
        self.health_button = QPushButton("Run health checks")
        self.health_button.clicked.connect(self.check_health)
        provider_controls.addWidget(self.health_button)
        self.health_label = QLabel("")
        self.health_label.setObjectName("Muted")
        provider_controls.addWidget(self.health_label, 1)
        provider_card.add_layout(provider_controls)
        self.layout.addWidget(provider_card)

        permission_card = Card("Permissions")
        row = QHBoxLayout()
        row.addWidget(QLabel("Mode"))
        self.mode = QComboBox()
        self.mode.addItems(["strict", "balanced", "trusted"])
        row.addWidget(self.mode)
        self.voice_enabled = QCheckBox("Enable voice subsystem")
        row.addWidget(self.voice_enabled)
        row.addStretch(1)
        save = QPushButton("Save settings")
        save.setObjectName("Primary")
        save.clicked.connect(self.save)
        row.addWidget(save)
        permission_card.add_layout(row)
        self.mode_help = QLabel(
            "strict: writes and commands always ask. balanced: writes and commands ask. "
            "trusted: writes and commands run; destructive actions still ask."
        )
        self.mode_help.setObjectName("Muted")
        self.mode_help.setWordWrap(True)
        permission_card.add(self.mode_help)
        self.layout.addWidget(permission_card)

        environment_card = Card("Environment")
        self.environment = QTextBrowser()
        self.environment.setFixedHeight(150)
        environment_card.add(self.environment)
        self.layout.addWidget(environment_card, 1)

        refresh = QPushButton("Reload")
        refresh.clicked.connect(self.refresh)
        self.layout.addWidget(refresh)
        self.refresh()

    def refresh(self) -> None:
        self.call(lambda: self.client.get("/api/providers"), self.render_providers)
        self.call(lambda: self.client.get("/api/settings"), self.render_settings)

    def render_providers(self, payload: dict[str, Any]) -> None:
        rows = payload.get("providers", [])
        self.providers.setRowCount(len(rows))
        for index, row in enumerate(rows):
            self.providers.setItem(index, 0, QTableWidgetItem(row["id"]))
            self.providers.setItem(index, 1, QTableWidgetItem("yes" if row["enabled"] else "no"))
            self.providers.setItem(index, 2, QTableWidgetItem("set" if row["has_key"] else f"missing {row.get('key_env') or ''}"))
            self.providers.setItem(index, 3, QTableWidgetItem(str(len(row.get("models", [])))))
            self.providers.setItem(index, 4, QTableWidgetItem(str(row.get("requests", 0))))
        if payload.get("resolve_error"):
            self.health_label.setText(f"Default model: {payload['resolve_error']}")
        else:
            self.health_label.setText(f"Default model: {payload.get('default_model')}")

    def render_settings(self, payload: dict[str, Any]) -> None:
        mode = payload.get("permission_mode", "balanced")
        self.mode.setCurrentText(mode)
        self.voice_enabled.setChecked(bool(payload.get("voice", {}).get("enabled")))
        lines = [
            f"API: {self.client.base}",
            f"Data dir: {payload.get('data_dir')}",
            f"Allowed roots: {', '.join(payload.get('allowed_roots', []))}",
            f"Remote access: {'enabled' if payload.get('remote_enabled') else 'local only'}",
            f"Voice: {payload.get('voice')}",
        ]
        self.environment.setPlainText("\n".join(lines))

    def save(self) -> None:
        payload = {
            "permission_mode": self.mode.currentText(),
            "voice_enabled": self.voice_enabled.isChecked(),
            "ui": {"theme": "nova"},
        }
        self.call(
            lambda: self.client.put("/api/settings", payload),
            lambda result: self.render_settings(result),
        )

    def check_health(self) -> None:
        self.health_label.setText("Checking providers…")
        self.call(
            lambda: self.client.post("/api/providers/health"),
            lambda payload: self.health_label.setText(
                " · ".join(
                    f"{row['provider']}: {'ok' if row['ok'] else 'fail'}"
                    for row in payload.get("providers", [])
                )
                or "No enabled providers"
            ),
        )
