"""Base page with background API calls and error banners."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import QLabel, QMessageBox, QVBoxLayout, QWidget

from apps.desktop.api import CallThread, NovaClient


class BasePage(QWidget):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__()
        self.client = client
        self.main = main
        self._threads: list[CallThread] = []
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(26, 22, 26, 22)
        self.layout.setSpacing(14)

    def call(
        self,
        fn: Callable[[], Any],
        on_done: Callable[[Any], None],
        *,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        thread = CallThread(fn, self)

        def handle_done(result: Any) -> None:
            self._cleanup(thread)
            try:
                on_done(result)
            except Exception as exc:  # noqa: BLE001 - UI must not crash on a bad payload
                self.error(f"Could not render the response: {exc}")

        def handle_error(message: str) -> None:
            self._cleanup(thread)
            if on_error is not None:
                on_error(message)
            else:
                self.error(message)

        thread.done.connect(handle_done)
        thread.failed.connect(handle_error)
        self._threads.append(thread)
        thread.start()

    def _cleanup(self, thread: CallThread) -> None:
        if thread in self._threads:
            self._threads.remove(thread)
        thread.deleteLater()

    def error(self, message: str) -> None:
        label = QLabel(message)
        label.setObjectName("ErrorText")
        label.setWordWrap(True)
        self.layout.addWidget(label)
        QMessageBox.warning(self, "NOVA", message)
        from PySide6.QtCore import QTimer

        QTimer.singleShot(6000, label.deleteLater)

    def info(self, message: str) -> None:
        QMessageBox.information(self, "NOVA", message)

    def navigate(self, key: str) -> None:
        if self.main is not None:
            self.main.show_page(key)
