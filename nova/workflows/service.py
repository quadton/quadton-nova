"""Workflow service: validation, execution handlers and trigger scheduling."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import httpx

from nova.core.config import Settings
from nova.core.errors import ToolError
from nova.core.events import EventBus
from nova.providers.base import ChatMessage
from nova.providers.registry import ProviderRegistry
from nova.research.service import ResearchService
from nova.tools.base import ToolContext
from nova.workflows.definition import WorkflowDefinition, node_catalogue
from nova.workflows.engine import (
    NodeContext,
    NodeResult,
    RunResult,
    WorkflowEngine,
    evaluate_condition,
    interpolate,
)
from nova.workflows.store import WorkflowStore


class WorkflowService:
    def __init__(
        self,
        *,
        settings: Settings,
        store: WorkflowStore,
        bus: EventBus,
        tools: Any,
        research: ResearchService,
        providers: ProviderRegistry,
        services: Any = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.bus = bus
        self.tools = tools
        self.research = research
        self.providers = providers
        self.services = services
        self._last_run: dict[str, float] = {}
        self._watchers: dict[str, dict[str, float]] = {}
        self._scheduler_task: asyncio.Task | None = None
        self._running: set[str] = set()
        self.handlers = self._build_handlers()
        self.engine = WorkflowEngine(self.handlers)

    # ---- CRUD ------------------------------------------------------------
    async def list(self) -> list[dict[str, Any]]:
        return await self.store.list()

    async def get(self, workflow_id: str) -> dict[str, Any]:
        return await self.store.get(workflow_id)

    async def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        definition = WorkflowDefinition.parse(payload.get("definition") or {}).model_dump()
        return await self.store.create(
            payload.get("name") or "Untitled workflow",
            definition,
            description=payload.get("description", ""),
            enabled=bool(payload.get("enabled", True)),
        )

    async def update(self, workflow_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        changes = dict(payload)
        if payload.get("definition") is not None:
            changes["definition"] = WorkflowDefinition.parse(payload["definition"]).model_dump()
        return await self.store.update(workflow_id, changes)

    async def delete(self, workflow_id: str) -> None:
        await self.store.delete(workflow_id)

    def catalogue(self) -> dict[str, Any]:
        return {
            "nodes": node_catalogue(),
            "tools": [t["name"] for t in self.tools.describe()],
        }

    def export(self, workflow: dict[str, Any]) -> str:
        return json.dumps(
            {
                "name": workflow["name"],
                "description": workflow["description"],
                "definition": workflow["definition"],
            },
            indent=2,
        )

    async def import_workflow(self, raw: str) -> dict[str, Any]:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ToolError(f"Import file is not valid JSON: {exc}") from exc
        if "definition" not in payload:
            raise ToolError("Import file must contain a 'definition' object")
        return await self.create(payload)

    async def runs(self, workflow_id: str, limit: int = 20) -> list[dict[str, Any]]:
        return await self.store.runs(workflow_id, limit=limit)

    # ---- execution -------------------------------------------------------
    async def run(
        self,
        workflow_id: str,
        *,
        trigger: str = "manual",
        payload: Any = None,
        force: bool = False,
    ) -> dict[str, Any]:
        row = await self.store.get(workflow_id)
        if not row["enabled"] and not force:
            raise ToolError(f"Workflow '{row['name']}' is disabled")
        if workflow_id in self._running:
            raise ToolError(f"Workflow '{row['name']}' is already running")
        self._running.add(workflow_id)
        definition = WorkflowDefinition.parse(row["definition"])
        await self.bus.emit("workflow.started", workflow_id=workflow_id, name=row["name"], trigger=trigger)
        try:
            result: RunResult = await self.engine.run(definition, trigger=trigger, payload=payload)
            stored = await self.store.record_run(workflow_id, result.to_dict())
            await self.bus.emit(
                "workflow.finished",
                workflow_id=workflow_id,
                run_id=result.id,
                status=result.status,
                error=result.error,
            )
            return {**result.to_dict(), "workflow_id": workflow_id, "stored_id": stored["id"]}
        finally:
            self._running.discard(workflow_id)

    # ---- scheduler -------------------------------------------------------
    async def start_scheduler(self, interval: float = 15.0) -> None:
        if self._scheduler_task is not None:
            return
        self._scheduler_task = asyncio.create_task(self._scheduler_loop(interval))

    async def stop_scheduler(self) -> None:
        if self._scheduler_task is not None:
            self._scheduler_task.cancel()
            try:
                await self._scheduler_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._scheduler_task = None

    async def _scheduler_loop(self, interval: float) -> None:
        while True:
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the loop must survive
                await self.bus.emit("workflow.scheduler_error", error=str(exc))
            await asyncio.sleep(interval)

    async def _tick(self) -> None:
        now = time.monotonic()
        for row in await self.store.list():
            if not row["enabled"]:
                continue
            try:
                definition = WorkflowDefinition.parse(row["definition"])
            except Exception:  # noqa: BLE001 - a broken workflow must not stop others
                continue
            for node in definition.triggers():
                if node.type == "trigger.schedule":
                    interval = max(float(node.config.get("interval_seconds", 3600)), 10.0)
                    last = self._last_run.get(row["id"], now)
                    if now - last >= interval and row["id"] not in self._running:
                        self._last_run[row["id"]] = now
                        asyncio.create_task(self._run_scheduled(row["id"]))
                elif node.type == "trigger.file_watch":
                    await self._check_watch(row, node.config)

    async def _run_scheduled(self, workflow_id: str) -> None:
        try:
            await self.run(workflow_id, trigger="schedule")
        except ToolError:
            pass

    async def _check_watch(self, row: dict[str, Any], config: dict[str, Any]) -> None:
        raw_dir = str(config.get("directory") or "").strip()
        if not raw_dir:
            return
        try:
            directory = Path(raw_dir).expanduser().resolve()
        except OSError:
            return
        if not directory.is_dir() or not self._allowed(directory):
            return
        pattern = str(config.get("pattern") or "*")
        snapshot: dict[str, float] = {}
        try:
            for path in directory.glob(pattern):
                if path.is_file():
                    snapshot[str(path)] = path.stat().st_mtime
        except OSError:
            return
        previous = self._watchers.get(row["id"])
        self._watchers[row["id"]] = snapshot
        if previous is None:
            return
        changed = [p for p, mtime in snapshot.items() if previous.get(p) != mtime]
        if changed and row["id"] not in self._running:
            asyncio.create_task(self._run_watched(row["id"], changed))

    async def _run_watched(self, workflow_id: str, files: list[str]) -> None:
        try:
            await self.run(workflow_id, trigger="file_watch", payload={"changed_files": files})
        except ToolError:
            pass

    def _allowed(self, path: Path) -> bool:
        if self.services is None:
            return False
        try:
            self.services.policy.guard_path(str(path))
            return True
        except Exception:  # noqa: BLE001
            return False

    # ---- node handlers ---------------------------------------------------
    def _build_handlers(self) -> dict[str, Any]:
        return {
            "trigger.manual": self._trigger,
            "trigger.schedule": self._trigger,
            "trigger.file_watch": self._trigger,
            "trigger.webhook": self._trigger,
            "action.ai_prompt": self._ai_prompt,
            "action.tool": self._tool,
            "action.agent": self._agent,
            "action.file_read": self._file_read,
            "action.file_write": self._file_write,
            "action.file_search": self._file_search,
            "action.web_search": self._web_search,
            "action.http_request": self._http_request,
            "action.notify": self._notify,
            "logic.condition": self._condition,
            "logic.delay": self._delay,
            "logic.loop": self._loop,
            "logic.merge": self._merge,
        }

    async def _trigger(self, ctx: NodeContext) -> NodeResult:
        return NodeResult(output=ctx.variables.get("input"), label="triggered")

    async def _ai_prompt(self, ctx: NodeContext) -> NodeResult:
        prompt = ctx.text("prompt")
        if not prompt:
            raise ToolError("AI prompt node has an empty prompt")
        system = ctx.text("system") or "You are NOVA, a concise operational assistant."
        model = ctx.config("model")
        chunks: list[str] = []
        async for delta in self.providers.stream(
            model,
            {
                "messages": [ChatMessage(role="user", content=prompt)],
                "system": system,
                "temperature": 0.2,
            },
        ):
            if delta.text:
                chunks.append(delta.text)
        return NodeResult(output="".join(chunks).strip(), label="ai_prompt")

    async def _tool(self, ctx: NodeContext) -> NodeResult:
        name = ctx.text("tool")
        raw_args = ctx.config("arguments") or {}
        args = {
            key: (
                interpolate(value, ctx.variables) if isinstance(value, str) else value
            )
            for key, value in raw_args.items()
        }
        result = await self.tools.execute(
            name, args, ToolContext(services=self.services, agent="workflow")
        )
        if not result.ok:
            raise ToolError(result.error or "Tool failed")
        return NodeResult(output=result.data or result.output, label=name)

    async def _agent(self, ctx: NodeContext) -> NodeResult:
        if self.services is None:
            raise ToolError("Workflow service has no agent runtime")
        agent = ctx.text("agent") or "assistant"
        task = ctx.text("task")
        if not task:
            raise ToolError("Agent node has an empty task")
        result = await self.services.core.run_agent_once(agent, task)
        return NodeResult(output=result.get("content", ""), label=agent)

    async def _file_read(self, ctx: NodeContext) -> NodeResult:
        path = ctx.text("path")
        result = await self.tools.execute(
            "fs_read", {"path": path}, ToolContext(services=self.services, agent="workflow")
        )
        if not result.ok:
            raise ToolError(result.error or "Read failed")
        return NodeResult(output=result.output)

    async def _file_write(self, ctx: NodeContext) -> NodeResult:
        path = ctx.text("path")
        content = ctx.text("content")
        result = await self.tools.execute(
            "fs_write",
            {"path": path, "content": content},
            ToolContext(services=self.services, agent="workflow"),
        )
        if not result.ok:
            raise ToolError(result.error or "Write failed")
        return NodeResult(output=path)

    async def _file_search(self, ctx: NodeContext) -> NodeResult:
        args = {"directory": ctx.text("directory"), "pattern": ctx.text("pattern") or "*"}
        result = await self.tools.execute(
            "fs_search", args, ToolContext(services=self.services, agent="workflow")
        )
        if not result.ok:
            raise ToolError(result.error or "Search failed")
        return NodeResult(output=result.output)

    async def _web_search(self, ctx: NodeContext) -> NodeResult:
        query = ctx.text("query")
        results = await self.research.search(query, limit=int(ctx.config("limit", 5)))
        return NodeResult(output=results)

    async def _http_request(self, ctx: NodeContext) -> NodeResult:
        url = ctx.text("url")
        if not url.startswith(("http://", "https://")):
            raise ToolError("HTTP request node needs an http(s) URL")
        method = str(ctx.config("method", "GET")).upper()
        headers = {str(k): interpolate(str(v), ctx.variables) for k, v in (ctx.config("headers") or {}).items()}
        body = ctx.config("body")
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
            response = await client.request(method, url, headers=headers, json=body)
        if response.status_code >= 400:
            raise ToolError(f"HTTP {response.status_code} from {url}")
        text = response.text[:20_000]
        try:
            return NodeResult(output=response.json())
        except ValueError:
            return NodeResult(output=text)

    async def _notify(self, ctx: NodeContext) -> NodeResult:
        message = ctx.text("message")
        await self.bus.emit("notification", level=ctx.config("level", "info"), message=message)
        return NodeResult(output=message)

    async def _condition(self, ctx: NodeContext) -> NodeResult:
        expression = str(ctx.config("expression") or "")
        outcome = evaluate_condition(expression, ctx.variables)
        return NodeResult(output=outcome, when="true" if outcome else "false")

    async def _delay(self, ctx: NodeContext) -> NodeResult:
        seconds = min(float(ctx.config("seconds", 1)), 300.0)
        await asyncio.sleep(seconds)
        return NodeResult(output={"slept": seconds})

    async def _loop(self, ctx: NodeContext) -> NodeResult:
        raw = ctx.config("items")
        items: Any = raw
        if isinstance(raw, str):
            resolved = raw
            if "{{" in raw:
                from nova.workflows.engine import resolve_path

                key = raw.strip().strip("{}").strip()
                resolved = resolve_path(ctx.variables, key)
            items = resolved if isinstance(resolved, list) else ctx.input
        if not isinstance(items, list):
            items = [items] if items not in (None, "") else []
        max_iterations = min(int(ctx.config("max_iterations", 25)), 100)
        return NodeResult(output=items[:max_iterations])

    async def _merge(self, ctx: NodeContext) -> NodeResult:
        return NodeResult(output=ctx.input)

    async def close(self) -> None:
        await self.stop_scheduler()
