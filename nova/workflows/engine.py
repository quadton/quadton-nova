"""Workflow execution engine, independent of the visual editor and the database."""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from nova.core.errors import NovaError
from nova.workflows.definition import WorkflowDefinition, WorkflowNode

PLACEHOLDER = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def resolve_path(variables: dict[str, Any], path: str) -> Any:
    if path in variables:
        return variables[path]
    current: Any = variables
    for part in path.split("."):
        part = part.strip()
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            current = current[index] if index < len(current) else None
        else:
            return None
        if current is None:
            return None
    return current


def interpolate(text: str, variables: dict[str, Any]) -> str:
    def replace(match: re.Match[str]) -> str:
        value = resolve_path(variables, match.group(1))
        if value is None:
            return ""
        if isinstance(value, (dict, list)):
            import json

            return json.dumps(value)
        return str(value)

    return PLACEHOLDER.sub(replace, text)


def evaluate_condition(expression: str, variables: dict[str, Any]) -> bool:
    """Small, safe comparison evaluator. No eval(), no attribute access."""
    expr = expression.strip()
    if not expr:
        return False
    if "{{" in expr:
        expr = interpolate(expr, variables)
    for operator in (" contains ", " == ", " != ", " >= ", " <= ", " > ", " < "):
        if operator in expr:
            left, _, right = expr.partition(operator)
            left_v = _literal(left)
            right_v = _literal(right)
            try:
                if operator.strip() == "contains":
                    return str(right_v) in str(left_v)
                if operator.strip() == "==":
                    return left_v == right_v
                if operator.strip() == "!=":
                    return left_v != right_v
                if operator.strip() == ">=":
                    return float(left_v) >= float(right_v)
                if operator.strip() == "<=":
                    return float(left_v) <= float(right_v)
                if operator.strip() == ">":
                    return float(left_v) > float(right_v)
                if operator.strip() == "<":
                    return float(left_v) < float(right_v)
            except (TypeError, ValueError):
                return False
    lowered = expr.strip().lower()
    return lowered not in ("", "false", "0", "no", "none", "null")


def _literal(raw: str) -> Any:
    value = raw.strip()
    quote = value[:1]
    if len(value) >= 2 and quote in ("'", '"') and value.endswith(quote):
        return value[1:-1]
    lowered = value.lower()
    if lowered in ("true", "yes"):
        return True
    if lowered in ("false", "no"):
        return False
    if lowered in ("null", "none"):
        return None
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


@dataclass
class NodeContext:
    node: WorkflowNode
    variables: dict[str, Any]
    input: Any = None
    run_id: str = ""
    workflow_id: str = ""
    iteration: int | None = None

    def config(self, key: str, default: Any = None) -> Any:
        return self.node.config.get(key, default)

    def text(self, key: str, default: str = "") -> str:
        return interpolate(str(self.node.config.get(key, default) or ""), self.variables)


@dataclass
class NodeResult:
    output: Any = None
    when: str | None = None
    label: str = ""


NodeHandler = Callable[[NodeContext], Awaitable[NodeResult]]


@dataclass
class RunResult:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "succeeded"
    trigger: str = "manual"
    logs: list[dict[str, Any]] = field(default_factory=list)
    output: Any = None
    error: str | None = None
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    finished_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "trigger": self.trigger,
            "logs": self.logs,
            "output": self.output,
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


class WorkflowEngine:
    def __init__(self, handlers: dict[str, NodeHandler], *, max_steps: int = 200) -> None:
        self.handlers = handlers
        self.max_steps = max_steps

    async def run(
        self,
        definition: WorkflowDefinition,
        *,
        trigger: str = "manual",
        payload: Any = None,
        on_log: Callable[[dict[str, Any]], None] | None = None,
    ) -> RunResult:
        result = RunResult(trigger=trigger)
        variables: dict[str, Any] = {"trigger": trigger, "input": payload, **definition.variables}
        steps = 0
        queue: deque[tuple[WorkflowNode, Any]] = deque(
            (node, payload) for node in definition.triggers()
        )
        executed_once: set[str] = set()
        while queue and steps < self.max_steps:
            node, incoming = queue.popleft()
            steps += 1
            entry, outputs = await self._execute(node, variables, incoming, result)
            result.logs.append(entry)
            if on_log:
                on_log(entry)
            result.output = outputs
            if entry["status"] == "failed":
                result.status = "failed"
                result.error = entry.get("error")
                break
            when = entry.get("when")
            if node.type == "logic.loop" and entry["status"] == "succeeded":
                items = outputs if isinstance(outputs, list) else []
                for index, item in enumerate(items):
                    variables["item"] = item
                    variables["index"] = index
                    for edge in definition.outgoing(node.id):
                        if edge.when and when and edge.when != when:
                            continue
                        await self._run_branch(definition, edge.target, variables, result, set())
                        if result.status == "failed" or steps >= self.max_steps:
                            break
                    if result.status == "failed" or steps >= self.max_steps:
                        break
                continue
            for edge in definition.outgoing(node.id):
                if when and edge.when and edge.when != when:
                    continue
                if not when and edge.when:
                    continue
                target = definition.node(edge.target)
                if target is None:
                    continue
                if target.id in executed_once and target.kind != "trigger":
                    # Prevent A→B→A cycles from looping forever; logic.loop handles repetition.
                    continue
                executed_once.add(target.id)
                queue.append((target, outputs))
            if node.kind == "trigger":
                executed_once.add(node.id)
        if steps >= self.max_steps:
            result.status = "failed"
            result.error = f"Workflow exceeded the {self.max_steps}-step budget"
        result.finished_at = datetime.now(UTC).isoformat()
        return result

    async def _run_branch(
        self,
        definition: WorkflowDefinition,
        start_id: str,
        variables: dict[str, Any],
        run: RunResult,
        visited: set[str],
    ) -> None:
        """Execute a linear chain for one loop iteration until a merge node."""
        node = definition.node(start_id)
        guard = 0
        while node is not None and guard < self.max_steps:
            guard += 1
            if node.id in visited:
                return
            visited.add(node.id)
            entry, output = await self._execute(node, variables, variables.get("last"), run)
            run.logs.append(entry)
            if entry["status"] == "failed":
                run.status = "failed"
                run.error = entry.get("error")
                return
            nodes = variables.setdefault("nodes", {})
            if isinstance(nodes, dict):
                nodes[node.id] = output
            variables["last"] = output
            if node.type in ("logic.merge", "logic.loop"):
                return
            edges = [
                edge
                for edge in definition.outgoing(node.id)
                if edge.when is None or edge.when == entry.get("when")
            ]
            node = definition.node(edges[0].target) if edges else None

    async def _execute(
        self, node: WorkflowNode, variables: dict[str, Any], incoming: Any, run: RunResult
    ) -> tuple[dict[str, Any], Any]:
        started = time.perf_counter()
        handler = self.handlers.get(node.type)
        entry: dict[str, Any] = {
            "node_id": node.id,
            "type": node.type,
            "label": node.label or node.type,
            "started_at": datetime.now(UTC).isoformat(),
        }
        if handler is None:
            entry.update(status="failed", error=f"No handler for node type '{node.type}'")
            return entry, None
        ctx = NodeContext(
            node=node, variables=variables, input=incoming, run_id=run.id, workflow_id=""
        )
        try:
            outcome = await asyncio.wait_for(handler(ctx), timeout=600)
            entry.update(status="succeeded", output=_short(outcome.output), when=outcome.when)
            nodes = variables.setdefault("nodes", {})
            if isinstance(nodes, dict):
                nodes[node.id] = outcome.output
            variables["last"] = outcome.output
            return entry, outcome.output
        except (TimeoutError, NovaError) as exc:
            message = getattr(exc, "message", str(exc)) or "timed out"
            entry.update(status="failed", error=message)
            return entry, None
        except Exception as exc:  # noqa: BLE001 - one node must not crash the runner
            entry.update(status="failed", error=f"{type(exc).__name__}: {exc}")
            return entry, None
        finally:
            entry["duration_ms"] = int((time.perf_counter() - started) * 1000)


def _short(value: Any, limit: int = 800) -> Any:
    if isinstance(value, str):
        return value[:limit]
    if isinstance(value, (dict, list)):
        text = str(value)
        return text[:limit] + ("…" if len(text) > limit else "")
    return value
