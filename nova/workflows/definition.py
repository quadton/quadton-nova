"""Workflow graph definitions, node catalogue and validation."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError

from nova.core.errors import ValidationError

NODE_TYPES: dict[str, dict[str, Any]] = {
    "trigger.manual": {"kind": "trigger", "label": "Manual trigger", "config": {}},
    "trigger.schedule": {
        "kind": "trigger",
        "label": "Schedule",
        "config": {"interval_seconds": 3600},
    },
    "trigger.file_watch": {
        "kind": "trigger",
        "label": "File change",
        "config": {"directory": "", "pattern": "*"},
    },
    "trigger.webhook": {"kind": "trigger", "label": "Webhook", "config": {"secret": ""}},
    "action.ai_prompt": {"kind": "action", "label": "AI prompt", "config": {"prompt": ""}},
    "action.tool": {"kind": "action", "label": "Run tool", "config": {"tool": "", "arguments": {}}},
    "action.agent": {"kind": "action", "label": "Delegate to agent", "config": {"agent": "assistant", "task": ""}},
    "action.file_read": {"kind": "action", "label": "Read file", "config": {"path": ""}},
    "action.file_write": {"kind": "action", "label": "Write file", "config": {"path": "", "content": ""}},
    "action.file_search": {"kind": "action", "label": "Search files", "config": {"directory": "", "pattern": "*"}},
    "action.web_search": {"kind": "action", "label": "Web search", "config": {"query": ""}},
    "action.http_request": {"kind": "action", "label": "HTTP request", "config": {"url": "", "method": "GET"}},
    "action.notify": {"kind": "action", "label": "Notification", "config": {"message": ""}},
    "logic.condition": {"kind": "logic", "label": "Condition", "config": {"expression": ""}},
    "logic.delay": {"kind": "logic", "label": "Delay", "config": {"seconds": 1}},
    "logic.loop": {"kind": "logic", "label": "Loop", "config": {"items": "", "max_iterations": 25}},
    "logic.merge": {"kind": "logic", "label": "Merge", "config": {}},
}


class WorkflowNode(BaseModel):
    id: str
    type: str
    label: str = ""
    config: dict[str, Any] = Field(default_factory=dict)
    position: dict[str, float] = Field(default_factory=dict)

    @property
    def kind(self) -> str:
        return NODE_TYPES.get(self.type, {}).get("kind", "unknown")


class WorkflowEdge(BaseModel):
    id: str | None = None
    source: str
    target: str
    when: str | None = None
    label: str | None = None


class WorkflowDefinition(BaseModel):
    nodes: list[WorkflowNode] = Field(default_factory=list)
    edges: list[WorkflowEdge] = Field(default_factory=list)
    variables: dict[str, Any] = Field(default_factory=dict)

    def node(self, node_id: str) -> WorkflowNode | None:
        return next((n for n in self.nodes if n.id == node_id), None)

    def outgoing(self, node_id: str) -> list[WorkflowEdge]:
        return [e for e in self.edges if e.source == node_id]

    def triggers(self) -> list[WorkflowNode]:
        return [n for n in self.nodes if n.kind == "trigger"]

    def validate(self) -> WorkflowDefinition:
        from nova.core.errors import ValidationError

        if not self.nodes:
            raise ValidationError("A workflow needs at least one node")
        ids = [n.id for n in self.nodes]
        if len(ids) != len(set(ids)):
            raise ValidationError("Node ids must be unique")
        for node in self.nodes:
            if node.type not in NODE_TYPES:
                raise ValidationError(f"Unknown node type '{node.type}'")
        for edge in self.edges:
            for end in (edge.source, edge.target):
                if end not in ids:
                    raise ValidationError(f"Edge references unknown node '{end}'")
            if edge.source == edge.target:
                raise ValidationError(f"Node '{edge.source}' cannot connect to itself")
        if not self.triggers():
            raise ValidationError("A workflow needs at least one trigger node")
        return self

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> WorkflowDefinition:
        try:
            definition = cls.model_validate(raw)
        except PydanticValidationError as exc:
            raise ValidationError(f"Invalid workflow: {exc.errors()[:3]}") from exc
        return definition.validate()


def node_catalogue() -> list[dict[str, Any]]:
    return [{"type": key, **value} for key, value in NODE_TYPES.items()]
