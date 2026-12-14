"""Reusable desktop components."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.theme import MONO_STACK, markdown_css


class Card(QFrame):
    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(8)
        if title:
            label = QLabel(title.upper())
            label.setObjectName("CardTitle")
            self.body.addWidget(label)

    def add(self, widget: QWidget) -> QWidget:
        self.body.addWidget(widget)
        return widget

    def add_layout(self, layout: Any) -> Any:
        self.body.addLayout(layout)
        return layout


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 6)
        layout.setSpacing(2)
        heading = QLabel(title)
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("PageSubtitle")
            sub.setWordWrap(True)
            layout.addWidget(sub)


class StatCard(Card):
    def __init__(self, label: str, value: str = "—", hint: str = "") -> None:
        super().__init__()
        title = QLabel(label.upper())
        title.setObjectName("CardTitle")
        self.body.addWidget(title)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValue")
        self.body.addWidget(self.value_label)
        self.hint_label = QLabel(hint)
        self.hint_label.setObjectName("Muted")
        self.hint_label.setWordWrap(True)
        self.body.addWidget(self.hint_label)

    def set_value(self, value: str, hint: str | None = None) -> None:
        self.value_label.setText(value)
        if hint is not None:
            self.hint_label.setText(hint)


class Pill(QLabel):
    def __init__(self, text: str, tone: str = "neutral") -> None:
        super().__init__(text)
        self.setObjectName("Pill")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        colors = {
            "ok": "#3ecf8e",
            "warn": "#e5b567",
            "danger": "#ef6b6b",
            "accent": "#5b8cff",
        }
        if tone in colors:
            self.setStyleSheet(f"color: {colors[tone]};")


class MarkdownView(QTextBrowser):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setOpenExternalLinks(True)
        self.setReadOnly(True)
        font = QFont()
        font.setPointSize(10)
        self.setFont(font)
        self.document().setDefaultStyleSheet(markdown_css())
        self._buffer = ""

    def append_chunk(self, text: str) -> None:
        self._buffer += text
        self.render()

    def reset(self, text: str = "") -> None:
        self._buffer = text
        self.render()

    def render(self) -> None:
        try:
            self.setMarkdown(self._buffer or "…")
        except Exception:  # noqa: BLE001 - fall back to plain text for odd markdown
            self.setPlainText(self._buffer)
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    @property
    def text_content(self) -> str:
        return self._buffer


class EmptyState(QWidget):
    def __init__(self, title: str, detail: str = "", action: tuple[str, Callable] | None = None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(6)
        label = QLabel(title)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("font-size: 15px; font-weight: 600;")
        layout.addWidget(label)
        if detail:
            sub = QLabel(detail)
            sub.setObjectName("Muted")
            sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sub.setWordWrap(True)
            layout.addWidget(sub)
        if action:
            label_text, callback = action
            button = QPushButton(label_text)
            button.setObjectName("Primary")
            button.setFixedWidth(180)
            button.clicked.connect(callback)
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignCenter)


class ToolRow(QFrame):
    def __init__(self, title: str, detail: str = "", tone: str = "neutral") -> None:
        super().__init__()
        self.setStyleSheet("QFrame { border: none; }")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        name = QLabel(title)
        name.setStyleSheet(f"font-family: {MONO_STACK}; font-size: 11px;")
        layout.addWidget(name, 1)
        self.pill = Pill(detail or "ok", tone)
        layout.addWidget(self.pill)


def button(text: str, callback: Callable, *, primary: bool = False, danger: bool = False) -> QPushButton:
    widget = QPushButton(text)
    if primary:
        widget.setObjectName("Primary")
    if danger:
        widget.setObjectName("Danger")
    widget.clicked.connect(callback)
    return widget


def row(*widgets: QWidget, stretch: int | None = None) -> QWidget:
    container = QWidget()
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    for index, widget in enumerate(widgets):
        layout.addWidget(widget, 1 if (stretch is not None and index == stretch) else 0)
    return container
