"""Streaming chat panel shared by the Assistant and Coding pages."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.api import NovaClient, StreamThread
from apps.desktop.base import BasePage
from apps.desktop.widgets import Card, MarkdownView, PageHeader

TONE_COLORS = {"ok": "#3ecf8e", "warn": "#e5b567", "danger": "#ef6b6b"}


class ChatPanel(QWidget):
    def __init__(
        self,
        page: BasePage,
        client: NovaClient,
        *,
        agent: str | None = None,
        placeholder: str = "Ask NOVA to do something…",
    ) -> None:
        super().__init__()
        self.page = page
        self.client = client
        self.agent = agent
        self.conversation_id: str | None = None
        self.task_id: str | None = None
        self.stream: StreamThread | None = None
        self._user_text = ""
        self._assistant_text = ""
        self._attachments: list[str] = []
        self._approval_id: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.approval_bar = QFrame()
        self.approval_bar.setObjectName("Card")
        approval_layout = QHBoxLayout(self.approval_bar)
        self.approval_label = QLabel("")
        self.approval_label.setWordWrap(True)
        approval_layout.addWidget(self.approval_label, 1)
        self.approve_button = QPushButton("Approve")
        self.approve_button.setObjectName("Primary")
        self.reject_button = QPushButton("Reject")
        self.reject_button.setObjectName("Danger")
        approval_layout.addWidget(self.approve_button)
        approval_layout.addWidget(self.reject_button)
        self.approval_bar.hide()
        layout.addWidget(self.approval_bar)
        self.approve_button.clicked.connect(lambda: self.resolve_approval(True))
        self.reject_button.clicked.connect(lambda: self.resolve_approval(False))

        splitter = QSplitter(Qt.Orientation.Horizontal)
        transcript_card = Card()
        self.transcript = MarkdownView()
        self.transcript.reset("_Ready. Ask a question, or give NOVA a task._")
        transcript_card.add(self.transcript)

        activity_card = Card("Activity")
        activity_card.setMinimumWidth(240)
        activity_card.setMaximumWidth(340)
        self.activity = QListWidget()
        self.activity.setWordWrap(True)
        activity_card.add(self.activity)
        splitter.addWidget(transcript_card)
        splitter.addWidget(activity_card)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)

        composer = QFrame()
        composer.setObjectName("Card")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(12, 10, 12, 10)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(placeholder)
        self.input.setFixedHeight(74)
        composer_layout.addWidget(self.input)

        controls = QHBoxLayout()
        self.attach_button = QPushButton("Attach file")
        self.attach_button.clicked.connect(self.pick_attachment)
        self.attach_label = QLabel("")
        self.attach_label.setObjectName("Muted")
        self.new_button = QPushButton("New conversation")
        self.new_button.clicked.connect(self.new_conversation)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("Danger")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop)
        self.send_button = QPushButton("Send  ↵")
        self.send_button.setObjectName("Primary")
        self.send_button.clicked.connect(self.send)
        controls.addWidget(self.attach_button)
        controls.addWidget(self.attach_label, 1)
        controls.addWidget(self.new_button)
        controls.addWidget(self.stop_button)
        controls.addWidget(self.send_button)
        composer_layout.addLayout(controls)
        layout.addWidget(composer)
        self.input.installEventFilter(self)

    def eventFilter(self, obj: Any, event: Any) -> bool:
        if obj is self.input and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() in (
                Qt.KeyboardModifier.ControlModifier,
                Qt.KeyboardModifier.MetaModifier,
            ):
                self.send()
                return True
        return super().eventFilter(obj, event)

    def pick_attachment(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Attach files")
        if paths:
            self._attachments = paths[:6]
            names = ", ".join(p.rsplit("/", 1)[-1] for p in self._attachments)
            self.attach_label.setText(f"Attached: {names}")

    def send(self) -> None:
        message = self.input.toPlainText().strip()
        if not message or self.stream is not None:
            return
        self._user_text = message
        self._assistant_text = ""
        self.input.clear()
        self.activity.clear()
        self.transcript.reset(f"**You**\n\n{message}\n\n---\n\n**NOVA**\n\n")
        payload: dict[str, Any] = {"message": message, "attachments": self._attachments}
        if self.conversation_id:
            payload["conversation_id"] = self.conversation_id
        if self.agent:
            payload["agent"] = self.agent
        self.send_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self._attachments = []
        self.attach_label.setText("")
        self.approval_bar.hide()
        self._approval_id = None
        stream = StreamThread(self.client, payload, self)
        stream.event.connect(self.on_event)
        stream.failed.connect(self.on_failed)
        stream.finished_stream.connect(self.on_stream_done)
        self.stream = stream
        stream.start()

    def stop(self) -> None:
        if self.task_id:
            try:
                self.client.post(f"/api/tasks/{self.task_id}/cancel")
            except Exception:  # noqa: BLE001 - stop is best-effort
                pass
        if self.stream is not None:
            self.stream.stop()
        self.add_activity("cancellation requested", "warn")

    def new_conversation(self) -> None:
        self.conversation_id = None
        self.task_id = None
        self._assistant_text = ""
        self.activity.clear()
        self.approval_bar.hide()
        self.transcript.reset("_New conversation._")

    def on_event(self, event: dict[str, Any]) -> None:
        kind = event.get("type", "")
        data = event.get("data", {})
        if kind == "stream.ready":
            self.task_id = data.get("task_id")
            self.conversation_id = data.get("conversation_id") or self.conversation_id
        elif kind == "assistant.delta":
            self._assistant_text += data.get("text", "")
            self.transcript.reset(
                f"**You**\n\n{self._user_text}\n\n---\n\n**NOVA**\n\n{self._assistant_text}"
            )
        elif kind == "step.started":
            self.add_activity(f"▶ {data.get('agent', 'agent')}: {data.get('title', '')}")
        elif kind == "tool.requested":
            risk = data.get("risk", "")
            self.add_activity(
                f"⚙ {data.get('tool')} ({risk})", "warn" if risk not in ("read", "network") else "neutral"
            )
        elif kind == "tool.finished":
            state = "✓" if data.get("ok") else "✗"
            self.add_activity(
                f"{state} {data.get('tool')} · {data.get('duration_ms', 0)} ms",
                "ok" if data.get("ok") else "danger",
            )
        elif kind == "approval.requested":
            approval = data.get("approval", {})
            self._approval_id = approval.get("id")
            self.approval_label.setText(
                f"Approval needed for {approval.get('tool')}. {approval.get('reason', '')}"
            )
            self.approval_bar.show()
            self.add_activity(f"approval requested: {approval.get('tool')}", "warn")
        elif kind == "approval.resolved":
            self.approval_bar.hide()
            self.add_activity(
                "approval resolved", "ok" if data.get("approved") else "danger"
            )
        elif kind == "step.finished":
            tone = "ok" if data.get("status") == "completed" else "danger"
            self.add_activity(f"■ {data.get('agent')}: {data.get('status')}", tone)
        elif kind == "task.finished":
            status = data.get("status")
            if status == "completed":
                self.add_activity("task completed", "ok")
            else:
                message = data.get("error") or status
                self.add_activity(f"{status}: {message}", "danger")
                if not self._assistant_text:
                    self.transcript.reset(
                        f"**You**\n\n{self._user_text}\n\n---\n\n**NOVA**\n\n_{message}_"
                    )
        elif kind == "notification":
            self.add_activity(f"notification: {data.get('message', '')}")

    def on_failed(self, message: str) -> None:
        self.add_activity(message, "danger")
        self.transcript.reset(f"**NOVA**\n\n_Error: {message}_")
        self.send_button.setEnabled(True)
        self.stop_button.setEnabled(False)

    def on_stream_done(self) -> None:
        self.stream = None
        self.send_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.approval_bar.hide()

    def resolve_approval(self, approved: bool) -> None:
        if not self._approval_id:
            return
        approval_id = self._approval_id
        self._approval_id = None
        self.approval_bar.hide()
        self.page.call(
            lambda: self.client.post(f"/api/approvals/{approval_id}", {"approved": approved}),
            lambda _result: self.add_activity(
                "approval sent", "ok" if approved else "danger"
            ),
            on_error=lambda message: self.add_activity(message, "danger"),
        )

    def add_activity(self, text: str, tone: str = "neutral") -> None:
        item = QListWidgetItem(text)
        if tone in TONE_COLORS:
            from PySide6.QtGui import QColor

            item.setForeground(QColor(TONE_COLORS[tone]))
        self.activity.addItem(item)
        self.activity.scrollToBottom()


class AssistantPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader("Assistant", "Streaming answers, tool activity, approvals and task progress.")
        )
        self.panel = ChatPanel(self, client)
        self.layout.addWidget(self.panel, 1)

    def focus_input(self) -> None:
        self.panel.input.setFocus()


class CodingPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader(
                "Coding Agent",
                "Inspects the repository, edits code, runs commands and verifies results. "
                "Mutating actions ask for approval unless the permission mode is trusted.",
            )
        )
        self.panel = ChatPanel(
            self,
            client,
            agent="coding",
            placeholder="Inspect this repository, fix the failing tests and explain the change…",
        )
        self.layout.addWidget(self.panel, 1)


class AgentsPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader("Agents", "Ten specialists share one permission system and one event stream.")
        )
        card = Card("Registered agents")
        self.list = QListWidget()
        card.add(self.list)
        self.layout.addWidget(card, 1)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        self.layout.addWidget(self.refresh_button)
        self.refresh()

    def refresh(self) -> None:
        self.call(self.client.get_agents, self.render)

    def render(self, agents: list[dict[str, Any]]) -> None:
        self.list.clear()
        for agent in agents:
            tools = len(agent.get("tools", []))
            model = agent.get("configured_model") or "default model"
            self.list.addItem(
                QListWidgetItem(
                    f"{agent['title']}  ·  {agent['name']}\n"
                    f"{agent['description']}\n"
                    f"{tools} tools · {model}"
                )
            )
