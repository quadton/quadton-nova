"""Agent seam: one interface, ten specialised configurations."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from nova.core.errors import CancelledError, NovaError
from nova.tools.base import ToolResult


@dataclass(slots=True)
class AgentSpec:
    name: str
    title: str
    description: str
    system_prompt: str
    capabilities: list[str] = field(default_factory=list)
    tools: list[str] | None = None  # None = every registered tool
    model: str | None = None
    max_steps: int = 8
    temperature: float = 0.2
    kind: str = "worker"  # worker | planner | reviewer


@dataclass
class AgentContext:
    task_id: str | None = None
    conversation_id: str | None = None
    cancel_event: asyncio.Event | None = None
    memory_context: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def check_cancelled(self) -> None:
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise CancelledError("Task cancelled by the user.")


@dataclass
class AgentResult:
    agent: str
    content: str
    steps: int = 0
    tool_results: list[ToolResult] = field(default_factory=list)
    stopped_reason: str = "completed"
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "content": self.content,
            "steps": self.steps,
            "stopped_reason": self.stopped_reason,
            "error": self.error,
            "tools": [{"ok": r.ok, "output": r.for_model(300)} for r in self.tool_results],
        }


EmitFn = Callable[[str, dict[str, Any]], Awaitable[None]]


class BaseAgent:
    """Runs an LLM tool loop against the ToolRegistry.

    The agent never executes anything itself: tools are called through the
    registry, so permissions, approvals, timeouts and audit apply to every agent.
    """

    def __init__(self, spec: AgentSpec, services: Any) -> None:
        self.spec = spec
        self.services = services

    @property
    def name(self) -> str:
        return self.spec.name

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.spec.name,
            "title": self.spec.title,
            "description": self.spec.description,
            "capabilities": self.spec.capabilities,
            "tools": self.spec.tools or self.services.tools.names(),
            "model": self.spec.model,
            "kind": self.spec.kind,
        }

    async def run(
        self,
        task: str,
        ctx: AgentContext | None = None,
        *,
        emit: EmitFn | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> AgentResult:
        from nova.agents.runtime import run_tool_loop

        ctx = ctx or AgentContext()
        return await run_tool_loop(self, task, ctx, emit=emit, history=history)


class AgentRegistry:
    def __init__(self, services: Any) -> None:
        self.services = services
        self._agents: dict[str, BaseAgent] = {}

    def register(self, agent: BaseAgent) -> None:
        self._agents[agent.name] = agent

    def get(self, name: str) -> BaseAgent:
        agent = self._agents.get(name)
        if agent is None:
            raise NovaError(f"Unknown agent '{name}'. Available: {', '.join(sorted(self._agents))}")
        return agent

    def names(self) -> list[str]:
        return sorted(self._agents)

    def list(self) -> list[dict[str, Any]]:
        return [agent.describe() for agent in self._agents.values()]

    def pick(self, capability: str) -> BaseAgent | None:
        for agent in self._agents.values():
            if capability in agent.spec.capabilities:
                return agent
        return None
