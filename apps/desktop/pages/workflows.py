"""Automations and the workflow builder."""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.api import NovaClient
from apps.desktop.base import BasePage
from apps.desktop.widgets import Card, PageHeader

TEMPLATE = {
    "nodes": [
        {"id": "start", "type": "trigger.manual", "label": "Manual", "config": {},
         "position": {"x": 40, "y": 120}},
        {"id": "prompt", "type": "action.ai_prompt", "label": "AI prompt",
         "config": {"prompt": "Summarise the latest activity in one sentence."},
         "position": {"x": 320, "y": 120}},
        {"id": "notify", "type": "action.notify", "label": "Notify",
         "config": {"message": "{{nodes.prompt}}"}, "position": {"x": 620, "y": 120}},
    ],
    "edges": [
        {"source": "start", "target": "prompt"},
        {"source": "prompt", "target": "notify"},
    ],
}


class WorkflowsPage(BasePage):
    def __init__(self, client: NovaClient, main: Any = None) -> None:
        super().__init__(client, main)
        self.layout.addWidget(
            PageHeader("Automations", "Workflows run in the engine, not in this window.")
        )
        self.tabs = QTabWidget()
        self.tabs.addTab(self.build_list_tab(), "Automations")
        self.tabs.addTab(self.build_editor_tab(), "Workflow builder")
        self.layout.addWidget(self.tabs, 1)
        self.workflows: list[dict[str, Any]] = []
        self.current_id: str | None = None
        self.refresh()

    def set_builder_tab(self) -> None:
        self.tabs.setCurrentIndex(1)

    # ---- list tab --------------------------------------------------------
    def build_list_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = Card("Saved workflows")
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.on_select)
        left.add(self.list)
        right = Card("Run log")
        self.log = QTextBrowser()
        right.add(self.log)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)
        controls = QWidget()
        from PySide6.QtWidgets import QHBoxLayout

        row = QHBoxLayout(controls)
        row.setContentsMargins(0, 0, 0, 0)
        for label, callback in (
            ("Run", self.run_selected),
            ("Run history", self.load_runs),
            ("New template", self.new_template),
            ("Delete", self.delete_selected),
            ("Refresh", self.refresh),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addWidget(controls)
        return widget

    def refresh(self) -> None:
        self.call(self.client.get_workflows, self.render_list)

    def render_list(self, workflows: list[dict[str, Any]]) -> None:
        self.workflows = workflows
        self.list.clear()
        for workflow in workflows:
            state = "enabled" if workflow["enabled"] else "disabled"
            self.list.addItem(
                QListWidgetItem(f"{workflow['name']}  ·  v{workflow['version']}  ·  {state}")
            )

    def on_select(self, index: int) -> None:
        if 0 <= index < len(self.workflows):
            workflow = self.workflows[index]
            self.current_id = workflow["id"]
            self.name_input.setText(workflow["name"])
            self.editor.setPlainText(json.dumps(workflow["definition"], indent=2))
            self.load_runs()

    def run_selected(self) -> None:
        if not self.current_id:
            self.error("Select a workflow first")
            return
        self.log.setPlainText("Running…")
        self.call(
            lambda: self.client.post(f"/api/workflows/{self.current_id}/run"),
            self.render_run,
        )

    def render_run(self, run: dict[str, Any]) -> None:
        lines = [f"Run {run.get('id')} · {run.get('status')} · trigger {run.get('trigger')}", ""]
        for entry in run.get("logs", []):
            lines.append(
                f"[{entry.get('status')}] {entry.get('label')} ({entry.get('duration_ms', 0)} ms)"
            )
            if entry.get("error"):
                lines.append(f"    error: {entry['error']}")
            output = str(entry.get("output") or "")
            if output:
                lines.append(f"    {output[:400]}")
        if run.get("error"):
            lines.append(f"\nFailed: {run['error']}")
        self.log.setPlainText("\n".join(lines))

    def load_runs(self) -> None:
        if not self.current_id:
            return
        self.call(
            lambda: self.client.get(f"/api/workflows/{self.current_id}/runs"),
            self.render_history,
        )

    def render_history(self, runs: list[dict[str, Any]]) -> None:
        if not runs:
            self.log.setPlainText("No runs yet.")
            return
        lines = []
        for run in runs[:10]:
            lines.append(f"{run['started_at']} · {run['status']} · {run['trigger']}")
        self.log.setPlainText("\n".join(lines))

    def new_template(self) -> None:
        self.current_id = None
        self.name_input.setText("New workflow")
        self.editor.setPlainText(json.dumps(TEMPLATE, indent=2))
        self.list.clearSelection()

    def delete_selected(self) -> None:
        if not self.current_id:
            self.error("Select a workflow first")
            return
        if QMessageBox.question(self, "Delete workflow", "Delete this workflow and its runs?") != QMessageBox.StandardButton.Yes:
            return
        workflow_id = self.current_id
        self.current_id = None
        self.call(
            lambda: self.client.delete(f"/api/workflows/{workflow_id}"),
            lambda _result: self.refresh(),
        )

    # ---- editor tab ------------------------------------------------------
    def build_editor_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        from PySide6.QtWidgets import QHBoxLayout

        top = QHBoxLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Workflow name")
        top.addWidget(QLabel("Name"))
        top.addWidget(self.name_input, 1)
        self.save_button = QPushButton("Validate & save")
        self.save_button.setObjectName("Primary")
        self.save_button.clicked.connect(self.save)
        self.validate_button = QPushButton("Show node catalogue")
        self.validate_button.clicked.connect(self.show_catalogue)
        self.run_editor_button = QPushButton("Save & run")
        self.run_editor_button.clicked.connect(lambda: self.save(run_after=True))
        top.addWidget(self.save_button)
        top.addWidget(self.run_editor_button)
        top.addWidget(self.validate_button)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        palette = Card("Node palette")
        self.palette = QListWidget()
        self.palette.itemDoubleClicked.connect(self.insert_node_type)
        palette.add(self.palette)
        editor_card = Card("Definition (JSON)")
        self.editor = QPlainTextEdit()
        self.editor.setPlainText(json.dumps(TEMPLATE, indent=2))
        editor_card.add(self.editor)
        splitter.addWidget(palette)
        splitter.addWidget(editor_card)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter, 1)
        self.load_catalogue()
        return widget

    def load_catalogue(self) -> None:
        self.call(self.client.get_workflow_catalogue, self.render_catalogue)

    def render_catalogue(self, catalogue: dict[str, Any]) -> None:
        self.palette.clear()
        for node in catalogue.get("nodes", []):
            self.palette.addItem(
                QListWidgetItem(f"{node['label']}\n{node['type']}")
            )

    def insert_node_type(self, item: QListWidgetItem) -> None:
        node_type = item.text().split("\n")[-1].strip()
        config = {"nodes": [{"id": "start", "type": "trigger.manual"}], "edges": []}
        try:
            config = json.loads(self.editor.toPlainText())
        except json.JSONDecodeError:
            pass
        nodes = config.setdefault("nodes", [])
        new_id = f"node{len(nodes) + 1}"
        nodes.append({"id": new_id, "type": node_type, "label": item.text().split("\n")[0], "config": {}})
        self.editor.setPlainText(json.dumps(config, indent=2))

    def show_catalogue(self) -> None:
        self.load_catalogue()
        self.palette.setFocus()

    def save(self, run_after: bool = False) -> None:
        try:
            definition = json.loads(self.editor.toPlainText())
        except json.JSONDecodeError as exc:
            self.error(f"Invalid JSON: {exc}")
            return
        name = self.name_input.text().strip() or "Untitled workflow"
        payload = {"name": name, "definition": definition, "enabled": True}
        if self.current_id:
            fn = lambda: self.client.put(f"/api/workflows/{self.current_id}", payload)  # noqa: E731
        else:
            fn = lambda: self.client.post("/api/workflows", payload)  # noqa: E731

        def done(workflow: dict[str, Any]) -> None:
            self.current_id = workflow["id"]
            self.name_input.setText(workflow["name"])
            self.refresh()
            if run_after:
                self.log.setPlainText("Running…")
                self.call(
                    lambda: self.client.post(f"/api/workflows/{workflow['id']}/run"),
                    self.render_run,
                )
            else:
                self.log.setPlainText(f"Saved '{workflow['name']}' (v{workflow['version']}).")

        self.call(fn, done)
