"""HTTP API. Every route talks to the same Services the desktop app uses."""

from __future__ import annotations

import asyncio
import hmac
import json
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from nova.core.errors import ApprovalRequired, NotFoundError, NovaError
from nova.core.orchestrator import ChatInput
from nova.workflows.definition import WorkflowDefinition

router = APIRouter(prefix="/api")


# ---- auth ----------------------------------------------------------------
async def require_auth(request: Request) -> None:
    services = request.app.state.services
    settings = services.settings
    if not settings.remote_enabled:
        client = request.client.host if request.client else ""
        allowed = {"127.0.0.1", "::1", "localhost", "testclient", ""}
        if client not in allowed:
            raise HTTPException(status_code=403, detail="Remote access is disabled on this instance")
        return
    header = request.headers.get("authorization", "")
    provided = header[7:].strip() if header.lower().startswith("bearer ") else ""
    token = settings.remote_token or ""
    if not token or not provided or not hmac.compare_digest(provided, token):
        raise HTTPException(status_code=401, detail="Invalid or missing remote access token")


protected = APIRouter(dependencies=[Depends(require_auth)])


def _services(request: Request) -> Any:
    return request.app.state.services


# ---- models --------------------------------------------------------------
class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=100_000)
    conversation_id: str | None = None
    agent: str | None = None
    attachments: list[str] = Field(default_factory=list)
    model: str | None = None


class ApprovalBody(BaseModel):
    approved: bool


class ConversationBody(BaseModel):
    title: str = "New conversation"


class RenameBody(BaseModel):
    title: str


class MemoryBody(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    kind: str = "fact"
    tags: list[str] = Field(default_factory=list)
    importance: float = 0.5


class PathBody(BaseModel):
    path: str


class OrganizeBody(BaseModel):
    directory: str
    apply: bool = False
    confirmed: bool = False


class DuplicatesBody(BaseModel):
    directory: str
    min_size: int = 1


class WorkflowBody(BaseModel):
    name: str = "Untitled workflow"
    description: str = ""
    definition: dict[str, Any]
    enabled: bool = True


class WorkflowPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    definition: dict[str, Any] | None = None
    enabled: bool | None = None


class ResearchBody(BaseModel):
    query: str = Field(min_length=2)
    limit: int = 5


class SettingsBody(BaseModel):
    permission_mode: str | None = None
    ui: dict[str, Any] | None = None
    voice_enabled: bool | None = None


class SpeechBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class ImportBody(BaseModel):
    content: str


# ---- health --------------------------------------------------------------
@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    services = request.app.state.services
    return {
        "status": "ok",
        "app": "QUADTON NOVA",
        "providers": len(services.providers.enabled_providers()),
        "tools": len(services.tools.names()),
        "agents": len(services.agents.names()),
        "automation": services.automation.backend_name,
        "database": services.settings.database_url.split("///")[-1],
    }


# ---- chat & tasks --------------------------------------------------------
@protected.post("/chat")
async def chat(request: Request, body: ChatBody) -> dict[str, Any]:
    services = _services(request)
    task = await services.core.chat(
        ChatInput(
            message=body.message,
            conversation_id=body.conversation_id,
            agent=body.agent,
            attachments=body.attachments,
            model=body.model,
        )
    )
    return task


def sse(type_: str, data: dict[str, Any]) -> str:
    return f"event: {type_}\ndata: {json.dumps(data, default=str)}\n\n"


@protected.post("/chat/stream")
async def chat_stream(request: Request, body: ChatBody) -> StreamingResponse:
    services = _services(request)
    queue, close = services.bus.subscribe_queue("*")
    try:
        started = await services.core.submit(
            ChatInput(
                message=body.message,
                conversation_id=body.conversation_id,
                agent=body.agent,
                attachments=body.attachments,
                model=body.model,
            )
        )
    except Exception:
        close()
        raise
    task_id = started["task_id"]

    async def generator():
        try:
            yield sse("stream.ready", started)
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if event.task_id not in (None, task_id):
                    continue
                yield sse(event.type, {**event.data, "event_id": event.id})
                if event.type == "task.finished":
                    break
        finally:
            close()

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@protected.get("/events")
async def events(request: Request) -> StreamingResponse:
    services = _services(request)
    queue, close = services.bus.subscribe_queue("*")

    async def generator():
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield sse(event.type, event.to_dict())
        finally:
            close()

    return StreamingResponse(generator(), media_type="text/event-stream")


@protected.get("/tasks")
async def list_tasks(request: Request, status: str | None = None, limit: int = 50) -> list[dict]:
    return await _services(request).tasks.list(limit=limit, status=status)


@protected.get("/tasks/{task_id}")
async def get_task(request: Request, task_id: str) -> dict:
    return await _services(request).tasks.get(task_id)


@protected.post("/tasks/{task_id}/cancel")
async def cancel_task(request: Request, task_id: str) -> dict:
    cancelled = await _services(request).core.cancel(task_id)
    if not cancelled:
        raise NotFoundError("That task is not running")
    return {"cancelled": True, "task_id": task_id}


# ---- conversations -------------------------------------------------------
@protected.get("/conversations")
async def list_conversations(request: Request) -> list[dict]:
    return await _services(request).conversations.list()


@protected.post("/conversations")
async def create_conversation(request: Request, body: ConversationBody) -> dict:
    return await _services(request).conversations.create(body.title)


@protected.get("/conversations/{conversation_id}")
async def get_conversation(request: Request, conversation_id: str) -> dict:
    return await _services(request).conversations.get(conversation_id)


@protected.patch("/conversations/{conversation_id}")
async def rename_conversation(request: Request, conversation_id: str, body: RenameBody) -> dict:
    return await _services(request).conversations.rename(conversation_id, body.title)


@protected.delete("/conversations/{conversation_id}")
async def delete_conversation(request: Request, conversation_id: str) -> dict:
    await _services(request).conversations.delete(conversation_id)
    return {"deleted": conversation_id}


# ---- agents, tools, approvals -------------------------------------------
@protected.get("/agents")
async def agents(request: Request) -> list[dict]:
    services = _services(request)
    rows = services.agents.list()
    configs = services.settings.agents
    for row in rows:
        row["configured_model"] = configs[row["name"]].model if row["name"] in configs else None
    return rows


@protected.get("/tools")
async def tools(request: Request) -> list[dict]:
    return _services(request).tools.describe()


@protected.get("/approvals")
async def approvals(request: Request) -> list[dict]:
    return [r.to_dict() for r in _services(request).approvals.pending()]


@protected.post("/approvals/{approval_id}")
async def resolve_approval(request: Request, approval_id: str, body: ApprovalBody) -> dict:
    await _services(request).approvals.resolve(approval_id, body.approved)
    return {"approval_id": approval_id, "approved": body.approved}


@protected.post("/emergency-stop")
async def emergency_stop(request: Request) -> dict:
    return await _services(request).emergency_stop()


# ---- system --------------------------------------------------------------
@protected.get("/system")
async def system(request: Request) -> dict:
    return _services(request).monitor.snapshot()


@protected.get("/system/processes")
async def processes(request: Request, limit: int = 20, sort: str = "cpu") -> list[dict]:
    return _services(request).monitor.processes(limit=limit, sort=sort)


@protected.get("/system/capabilities")
async def capabilities(request: Request) -> dict:
    services = _services(request)
    return {
        "automation": services.automation.capabilities(),
        "voice": services.voice.status(),
        "permission_mode": services.policy.mode,
        "platform": _services(request).monitor.snapshot()["platform"],
    }


# ---- files ---------------------------------------------------------------
@protected.get("/files")
async def list_files(request: Request, path: str) -> dict:
    services = _services(request)

    directory = services.policy.guard_path(path, must_exist=True)
    if not directory.is_dir():
        raise NovaError(f"'{directory}' is not a directory")
    entries = []
    for child in sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:1000]:
        try:
            stat = child.stat()
            entries.append(
                {
                    "name": child.name,
                    "path": str(child),
                    "is_dir": child.is_dir(),
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                }
            )
        except OSError:
            continue
    return {"path": str(directory), "parent": str(directory.parent), "entries": entries}


@protected.get("/files/recent")
async def recent_files(request: Request, limit: int = 25) -> list[dict]:
    return _services(request).files.recent_files(limit=limit)


@protected.get("/files/read")
async def read_file(request: Request, path: str, max_chars: int = 60_000) -> dict:
    services = _services(request)
    target = services.policy.guard_path(path, must_exist=True)
    if not target.is_file():
        raise NovaError("That path is not a file")
    if target.stat().st_size > 2_000_000:
        raise NovaError("File is too large to preview (limit 2 MB)")
    raw = target.read_bytes()[: max(1000, min(max_chars, 200_000))]
    text = raw.decode("utf-8", "replace")
    return {"path": str(target), "name": target.name, "size": target.stat().st_size, "text": text}


@protected.post("/files/duplicates")
async def duplicates(request: Request, body: DuplicatesBody) -> dict:
    services = _services(request)
    directory = services.policy.guard_path(body.directory, must_exist=True)
    groups = services.files.find_duplicates(directory, min_size=body.min_size)
    return {
        "groups": groups,
        "reclaimable": sum(g[0]["size"] * (len(g) - 1) for g in groups),
    }


@protected.post("/files/organize/preview")
async def organize_preview(request: Request, body: OrganizeBody) -> dict:
    services = _services(request)
    directory = services.policy.guard_path(body.directory, must_exist=True)
    plan = services.files.plan_organization(directory)
    return {"plan": plan, "summary": services.files.describe_plan(plan)}


@protected.post("/files/organize/apply")
async def organize_apply(request: Request, body: OrganizeBody) -> dict:
    services = _services(request)
    directory = services.policy.guard_path(body.directory, must_exist=True)
    plan = services.files.plan_organization(directory)
    if not plan:
        return {"operations": [], "summary": "Nothing to organize."}
    if not body.confirmed:
        # The caller must show the plan and come back with confirmed=true.
        raise ApprovalRequired(
            f"Moving {len(plan)} file(s) needs confirmation. Review the plan, then confirm.",
            detail={"plan": plan, "summary": services.files.describe_plan(plan)},
        )
    operations = services.files.apply_plan(plan)
    await services.audit.record(
        "files.organize", target=str(directory), decision="executed", detail={"operations": len(operations)}
    )
    return {"operations": operations, "summary": services.files.describe_plan(plan)}


@protected.post("/files/undo")
async def undo_organize(request: Request) -> dict:
    return _services(request).files.undo_last()


# ---- memory --------------------------------------------------------------
@protected.get("/memory")
async def memory_list(request: Request, kind: str | None = None, limit: int = 100) -> list[dict]:
    return await _services(request).memory.list(limit=limit, kind=kind)


@protected.get("/memory/search")
async def memory_search(request: Request, q: str, limit: int = 8) -> list[dict]:
    return await _services(request).memory.search(q, limit=limit)


@protected.post("/memory")
async def memory_add(request: Request, body: MemoryBody) -> dict:
    return await _services(request).memory.add(
        body.content, kind=body.kind, tags=body.tags, importance=body.importance, source="user"
    )


@protected.delete("/memory/{memory_id}")
async def memory_delete(request: Request, memory_id: str) -> dict:
    await _services(request).memory.delete(memory_id)
    return {"deleted": memory_id}


@protected.delete("/memory")
async def memory_clear(request: Request, kind: str | None = None) -> dict:
    count = await _services(request).memory.clear(kind=kind)
    return {"deleted": count}


# ---- research ------------------------------------------------------------
@protected.post("/research")
async def research(request: Request, body: ResearchBody) -> dict:
    return await _services(request).research.research(body.query, limit=body.limit)


# ---- workflows -----------------------------------------------------------
@protected.get("/workflows")
async def workflows_list(request: Request) -> list[dict]:
    return await _services(request).workflows.list()


@protected.get("/workflows/catalogue")
async def workflows_catalogue(request: Request) -> dict:
    return _services(request).workflows.catalogue()


@protected.post("/workflows")
async def workflows_create(request: Request, body: WorkflowBody) -> dict:
    return await _services(request).workflows.create(body.model_dump())


@protected.post("/workflows/import")
async def workflows_import(request: Request, body: ImportBody) -> dict:
    return await _services(request).workflows.import_workflow(body.content)


@protected.get("/workflows/{workflow_id}")
async def workflows_get(request: Request, workflow_id: str) -> dict:
    return await _services(request).workflows.get(workflow_id)


@protected.put("/workflows/{workflow_id}")
async def workflows_update(request: Request, workflow_id: str, body: WorkflowPatch) -> dict:
    return await _services(request).workflows.update(
        workflow_id, {k: v for k, v in body.model_dump().items() if v is not None}
    )


@protected.delete("/workflows/{workflow_id}")
async def workflows_delete(request: Request, workflow_id: str) -> dict:
    await _services(request).workflows.delete(workflow_id)
    return {"deleted": workflow_id}


@protected.post("/workflows/{workflow_id}/run")
async def workflows_run(request: Request, workflow_id: str) -> dict:
    return await _services(request).workflows.run(workflow_id)


@protected.get("/workflows/{workflow_id}/runs")
async def workflows_runs(request: Request, workflow_id: str) -> list[dict]:
    return await _services(request).workflows.runs(workflow_id)


@protected.get("/workflows/{workflow_id}/export")
async def workflows_export(request: Request, workflow_id: str) -> PlainTextResponse:
    services = _services(request)
    workflow = await services.workflows.get(workflow_id)
    return PlainTextResponse(
        services.workflows.export(workflow),
        headers={"Content-Disposition": f'attachment; filename="{workflow_id}.json"'},
    )


@router.post("/workflows/{workflow_id}/webhook")
async def workflows_webhook(request: Request, workflow_id: str, payload: dict | None = None) -> dict:
    services = request.app.state.services
    workflow = await services.workflows.get(workflow_id)
    definition = WorkflowDefinition.parse(workflow["definition"])
    triggers = [n for n in definition.triggers() if n.type == "trigger.webhook"]
    if not triggers:
        raise HTTPException(status_code=404, detail="This workflow has no webhook trigger")
    expected = str(triggers[0].config.get("secret") or "")
    provided = request.headers.get("x-nova-webhook-secret", "")
    if not expected or not hmac.compare_digest(expected, provided):
        raise HTTPException(status_code=401, detail="Invalid webhook secret")
    return await services.workflows.run(workflow_id, trigger="webhook", payload=payload, force=True)


# ---- activity, audit, providers, settings -------------------------------
@protected.get("/activity")
async def activity(request: Request, limit: int = 60) -> dict:
    services = _services(request)
    return {
        "events": [e.to_dict() for e in services.bus.history("*", limit=limit)],
        "tasks": await services.tasks.list(limit=15),
        "runs": await services.workflow_store.recent_runs(limit=10),
    }


@protected.get("/audit")
async def audit(request: Request, limit: int = 100) -> list[dict]:
    return await _services(request).audit.list(limit=limit)


@protected.get("/providers")
async def providers(request: Request) -> dict:
    services = _services(request)
    return {
        "providers": services.providers.status(),
        "default_model": services.settings.default_model,
        "resolve_error": _resolve_error(services),
    }


def _resolve_error(services: Any) -> str | None:
    try:
        services.providers.resolve(None)
        return None
    except NovaError as exc:
        return exc.message


@protected.post("/providers/health")
async def providers_health(request: Request) -> dict:
    statuses = await _services(request).providers.health()
    return {
        "providers": [
            {"provider": s.provider, "ok": s.ok, "message": s.message, "latency_ms": s.latency_ms}
            for s in statuses
        ]
    }


@protected.get("/settings")
async def get_settings_endpoint(request: Request) -> dict:
    services = _services(request)
    settings = services.settings
    async with services.db.session() as session:
        from nova.db.models import SettingRecord

        row = await session.get(SettingRecord, "ui")
        ui = row.value if row else {}
    return {
        "permission_mode": services.policy.mode,
        "default_model": settings.default_model,
        "data_dir": str(settings.data_dir),
        "allowed_roots": [str(p) for p in settings.root_paths],
        "remote_enabled": settings.remote_enabled,
        "voice": services.voice.status(),
        "ui": ui,
        "env": settings.env,
    }


@protected.put("/settings")
async def update_settings(request: Request, body: SettingsBody) -> dict:
    services = _services(request)
    if body.permission_mode:
        if body.permission_mode not in ("strict", "balanced", "trusted"):
            raise NovaError("permission_mode must be strict, balanced or trusted")
        services.policy.mode = body.permission_mode
        services.settings.permission_mode = body.permission_mode
    if body.ui is not None:
        async with services.db.session() as session:
            from nova.db.models import SettingRecord

            row = await session.get(SettingRecord, "ui")
            if row is None:
                session.add(SettingRecord(key="ui", value=body.ui))
            else:
                row.value = body.ui
    if body.voice_enabled is not None:
        services.settings.voice.enabled = body.voice_enabled
        services.voice.settings.voice.enabled = body.voice_enabled
        services.voice._configure()
    await services.audit.record("settings.update", actor="user", decision="executed")
    return await get_settings_endpoint(request)


# ---- voice ---------------------------------------------------------------
@protected.get("/voice")
async def voice_status(request: Request) -> dict:
    return _services(request).voice.status()


@protected.post("/voice/speak")
async def voice_speak(request: Request, body: SpeechBody) -> dict:
    path = await _services(request).voice.speak(body.text)
    return {"path": str(path)}


@protected.post("/voice/transcribe")
async def voice_transcribe(request: Request, file: UploadFile = File(...)) -> dict:
    services = _services(request)
    import tempfile
    from pathlib import Path

    suffix = Path(file.filename or "audio.webm").suffix or ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
        handle.write(await file.read())
        temp_path = Path(handle.name)
    try:
        text = await services.voice.transcribe(temp_path)
    finally:
        temp_path.unlink(missing_ok=True)
    return {"text": text}


@router.get("/docs/features", include_in_schema=False)
async def features() -> JSONResponse:
    return JSONResponse(
        {
            "desktop": "apps/desktop",
            "dashboard": "apps/dashboard",
            "limitations": "docs/LIMITATIONS.md",
        }
    )


# Attach the authenticated route group (same /api prefix) to the main router.
router.include_router(protected)
