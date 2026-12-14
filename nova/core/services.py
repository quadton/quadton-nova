"""Service container: one place that wires every subsystem together."""

from __future__ import annotations

import asyncio
from typing import Any

from nova.agents.base import AgentRegistry, BaseAgent
from nova.agents.catalog import build_specs
from nova.automation.service import AutomationService
from nova.core.config import Settings, get_settings
from nova.core.conversations import ConversationRepo
from nova.core.events import EventBus
from nova.core.tasks import TaskManager
from nova.db.session import Database
from nova.files.manager import FileManager
from nova.memory.store import MemoryStore
from nova.monitoring.system import SystemMonitor
from nova.providers.registry import ProviderRegistry
from nova.research.service import ResearchService
from nova.security.approvals import ApprovalBroker, ApprovalRequest
from nova.security.audit import AuditLogger
from nova.security.policy import PermissionPolicy
from nova.tools.base import ToolRegistry
from nova.tools.catalog import build_registry
from nova.voice.service import VoiceService
from nova.workflows.service import WorkflowService
from nova.workflows.store import WorkflowStore


class Services:
    """Plain container so subsystems can reference each other without circular imports."""

    def __init__(self, **kwargs: Any) -> None:
        self.__dict__.update(kwargs)

    async def close(self) -> None:
        await self.core.shutdown()
        await self.workflows.close()
        await self.voice.close()
        await self.research.close()
        await self.providers.close()
        await self.db.close()

    async def emergency_stop(self) -> dict[str, Any]:
        stopped = await self.core.cancel_all()
        await self.approvals.deny_all()
        await self.bus.emit("system.emergency_stop", tasks_stopped=stopped)
        await self.audit.record(
            "system.emergency_stop", actor="user", decision="executed", detail={"tasks": stopped}
        )
        return {"tasks_stopped": stopped}


async def build_services(
    settings: Settings | None = None,
    *,
    provider_http_client: Any = None,
    automation_backend: Any = None,
    db_url: str | None = None,
    start_scheduler: bool = False,
) -> Services:
    from nova.core.orchestrator import NovaCore

    settings = settings or get_settings()
    settings.ensure_dirs()
    db = Database(db_url or settings.database_url)
    await db.init()

    bus = EventBus()
    policy = PermissionPolicy(settings)
    audit = AuditLogger(db)

    async def on_request(request: ApprovalRequest, _approved: bool, _actor: str) -> None:
        await audit.record(
            f"approval.{request.tool}",
            actor="agent",
            target=request.tool,
            decision="requested",
            detail={"approval_id": request.id, "arguments": request.arguments, "reason": request.reason},
        )

    async def on_resolve(request: ApprovalRequest, approved: bool, actor: str) -> None:
        await audit.record(
            f"approval.{request.tool}",
            actor=actor,
            target=request.tool,
            decision="approved" if approved else "rejected",
            detail={"approval_id": request.id, "arguments": request.arguments},
        )

    approvals = ApprovalBroker(
        bus,
        timeout=settings.approval_timeout,
        on_request=on_request,
        on_resolve=on_resolve,
    )
    providers = ProviderRegistry(settings, http_client=provider_http_client)
    memory = MemoryStore(db)
    files = FileManager(settings, policy)
    research = ResearchService(settings)
    monitor = SystemMonitor()
    automation = AutomationService(settings, backend=automation_backend)

    tools = ToolRegistry(bus=bus, policy=policy, approvals=approvals)
    build_registry(tools)

    conversations = ConversationRepo(db)
    tasks = TaskManager(db)
    store = WorkflowStore(db)

    services = Services(
        settings=settings,
        db=db,
        bus=bus,
        policy=policy,
        approvals=approvals,
        audit=audit,
        providers=providers,
        memory=memory,
        files=files,
        research=research,
        monitor=monitor,
        automation=automation,
        tools=tools,
        conversations=conversations,
        tasks=tasks,
        workflow_store=store,
        voice=VoiceService(settings, bus),
        agents=None,
        workflows=None,
        core=None,
    )

    tools.services = services
    agents = AgentRegistry(services)
    for spec in build_specs():
        if not settings.agent_config(spec.name).enabled:
            continue
        agents.register(BaseAgent(spec, services))
    services.agents = agents

    workflows = WorkflowService(
        settings=settings,
        store=store,
        bus=bus,
        tools=tools,
        research=research,
        providers=providers,
        services=services,
    )
    services.workflows = workflows
    services.core = NovaCore(services)
    if start_scheduler:
        await workflows.start_scheduler()
    return services


def run_async(coro: Any) -> Any:
    return asyncio.run(coro)
