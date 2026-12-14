"""Web research page."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QSplitter, QTextBrowser

from apps.desktop.api import NovaClient
from apps.desktop.base import BasePage
from apps.desktop.widgets import Card, PageHeader


class ResearchPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader("Web Research", "Live search and page reading. Sources are always real URLs.")
        )
        top = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("What should NOVA research?")
        self.query.returnPressed.connect(self.search)
        top.addWidget(self.query, 1)
        button = QPushButton("Research")
        button.setObjectName("Primary")
        button.clicked.connect(self.search)
        top.addWidget(button)
        self.layout.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        report_card = Card("Report")
        self.report = QTextBrowser()
        self.report.setOpenExternalLinks(True)
        report_card.add(self.report)
        sources_card = Card("Sources")
        self.sources = QTextBrowser()
        self.sources.setOpenExternalLinks(True)
        sources_card.add(self.sources)
        splitter.addWidget(report_card)
        splitter.addWidget(sources_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        self.layout.addWidget(splitter, 1)

    def search(self) -> None:
        query = self.query.text().strip()
        if not query:
            return
        self.report.setPlainText("Searching and reading sources…")
        self.sources.setPlainText("")
        self.call(
            lambda: self.client.post("/api/research", {"query": query, "limit": 6}),
            self.render_result,
        )

    def render_result(self, payload: dict[str, Any]) -> None:
        self.report.setMarkdown(payload.get("report", ""))
        lines = []
        for index, source in enumerate(payload.get("sources", []), start=1):
            lines.append(f"{index}. [{source.get('title', 'untitled')}]({source.get('url', '')})")
            if source.get("error"):
                lines.append(f"   could not read: {source['error']}")
        self.sources.setMarkdown("\n".join(lines) or "_No sources returned._")
