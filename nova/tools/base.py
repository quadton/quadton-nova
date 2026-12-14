"""Tool seam.

A Tool is a small interface with a large implementation behind it. Agents and
workflows never touch the OS, the network or the disk directly: they call
ToolRegistry.execute(name, args, ctx), which enforces permissions, timeouts,
cancellation and audit logging in one place.
"""

from __future__ import annotations

import abc
import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from nova.core.errors import ApprovalTimeout, CancelledError, PermissionDenied, ToolError
from nova.core.events import EventBus
from nova.providers.base import ToolSpec
from nova.security.approvals import ApprovalBroker
from nova.security.policy import Decision, PermissionPolicy, RiskLevel

if TYPE_CHECKING:  # pragma: no cover
    from nova.core.services import Services


@dataclass
class ToolContext:
    """Everything a tool may use. Injected, never constructed by the tool."""

    services: Services | None = None
    task_id: str | None = None
    conversation_id: str | None = None
    agent: str = "assistant"
    tool_call_id: str | None = None
    cancel_event: asyncio.Event | None = None

    @property
    def bus(self) -> EventBus:
        if self.services is None:
            raise ToolError("Tool context has no services")
        return self.services.bus

    @property
    def policy(self) -> PermissionPolicy:
        if self.services is None:
            raise ToolError("Tool context has no services")
        return self.services.policy

    @property
    def approvals(self) -> ApprovalBroker:
        if self.services is None:
            raise ToolError("Tool context has no services")
        return self.services.approvals

    def check_cancelled(self) -> None:
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise CancelledError("Task cancelled by the user.")


@dataclass
class ToolResult:
    ok: bool
    output: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    @classmethod
    def success(cls, output: str, **data: Any) -> ToolResult:
        return cls(ok=True, output=output, data=data)

    @classmethod
    def failure(cls, error: str, **data: Any) -> ToolResult:
        return cls(ok=False, output=f"Error: {error}", error=error, data=data)

    def for_model(self, limit: int = 12_000) -> str:
        text = self.output if self.ok else f"ERROR: {self.error}"
        if len(text) > limit:
            text = text[:limit] + f"\n…[{len(self.output) - limit} chars truncated]"
        return text


class Tool(abc.ABC):
    name: str
    description: str
    parameters: dict[str, Any]
    risk: RiskLevel = RiskLevel.READ
    timeout: float = 60.0
    force_approval: bool = False

    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, parameters=self.parameters)

    @abc.abstractmethod
    async def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Do the work. Raise ToolError for expected failures."""

    def validate(self, args: dict[str, Any]) -> dict[str, Any]:
        """Cheap schema validation for required fields and types."""
        schema = self.parameters or {}
        required = schema.get("required", [])
        for key in required:
            if key not in args:
                raise ToolError(f"Tool '{self.name}' requires parameter '{key}'")
        properties = schema.get("properties", {})
        for key, value in args.items():
            spec = properties.get(key)
            if not spec:
                continue
            expected = spec.get("type")
            if expected == "string" and not isinstance(value, str):
                raise ToolError(f"Parameter '{key}' must be a string")
            if expected == "integer" and isinstance(value, bool):
                raise ToolError(f"Parameter '{key}' must be an integer")
            if expected == "integer" and not isinstance(value, int):
                raise ToolError(f"Parameter '{key}' must be an integer")
            if expected == "number" and not isinstance(value, (int, float)):
                raise ToolError(f"Parameter '{key}' must be a number")
            if expected == "boolean" and not isinstance(value, bool):
                raise ToolError(f"Parameter '{key}' must be a boolean")
            if expected == "array" and not isinstance(value, list):
                raise ToolError(f"Parameter '{key}' must be an array")
            if expected == "object" and not isinstance(value, dict):
                raise ToolError(f"Parameter '{key}' must be an object")
        return args


class ToolRegistry:
    def __init__(
        self,
        *,
        bus: EventBus,
        policy: PermissionPolicy,
        approvals: ApprovalBroker,
        services: Services | None = None,
    ) -> None:
        self.bus = bus
        self.policy = policy
        self.approvals = approvals
        self.services = services
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def specs(self, only: list[str] | None = None) -> list[ToolSpec]:
        tools = self._tools.values() if only is None else [self._tools[n] for n in only if n in self._tools]
        return [tool.spec() for tool in tools]

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "risk": tool.risk.value,
                "parameters": tool.parameters,
            }
            for tool in self._tools.values()
        ]

    def decide(self, name: str, args: dict, *, mode: str | None = None) -> Decision:
        tool = self._tool(name)
        return self.policy.decide(
            tool.name, tool.risk, args, force_approval=tool.force_approval, mode=mode
        )

    async def execute(
        self,
        name: str,
        args: dict[str, Any] | None = None,
        ctx: ToolContext | None = None,
        *,
        preapproved: bool = False,
    ) -> ToolResult:
        tool = self._tool(name)
        args = tool.validate(dict(args or {}))
        ctx = ctx or ToolContext(services=self.services)
        if ctx.services is None:
            ctx.services = self.services

        decision = self.decide(name, args)
        await self.bus.emit(
            "tool.requested",
            task_id=ctx.task_id,
            conversation_id=ctx.conversation_id,
            tool=name,
            arguments=_redact(args),
            risk=tool.risk.value,
            decision=decision.effect,
        )
        if decision.effect == "deny":
            await self._audit(name, args, "denied", decision.reason, ctx)
            raise PermissionDenied(decision.reason)

        if decision.effect == "approve" and not preapproved:
            request, _ = await self.approvals.request(
                name,
                _redact(args),
                decision.reason,
                task_id=ctx.task_id,
                conversation_id=ctx.conversation_id,
            )
            approved = await self.approvals.wait(request)
            if not approved:
                await self._audit(name, args, "denied", "user rejected approval", ctx)
                raise PermissionDenied(f"The user rejected '{name}'.")
            preapproved = True
        await self._audit(name, args, "allowed", decision.reason, ctx)

        if ctx.cancel_event is not None and ctx.cancel_event.is_set():
            raise CancelledError("Task cancelled before tool execution.")

        started = asyncio.get_running_loop().time()
        try:
            result = await asyncio.wait_for(tool.run(args, ctx), timeout=tool.timeout)
        except TimeoutError:
            await self.bus.emit(
                "tool.failed", task_id=ctx.task_id, tool=name, error=f"Timed out after {tool.timeout:.0f}s"
            )
            result = ToolResult.failure(f"Tool '{name}' timed out after {tool.timeout:.0f}s")
        except (PermissionDenied, CancelledError):
            raise
        except ToolError as exc:
            result = ToolResult.failure(exc.message)
        except Exception as exc:  # noqa: BLE001 - a tool crash must not kill the task
            result = ToolResult.failure(f"{type(exc).__name__}: {exc}")

        elapsed = int((asyncio.get_running_loop().time() - started) * 1000)
        await self.bus.emit(
            "tool.finished",
            task_id=ctx.task_id,
            conversation_id=ctx.conversation_id,
            tool=name,
            ok=result.ok,
            duration_ms=elapsed,
            preview=result.for_model(600),
        )
        return result

    def _tool(self, name: str) -> Tool:
        tool = self._tools.get(name)
        if tool is None:
            raise ToolError(f"Unknown tool '{name}'. Available: {', '.join(self.names())}")
        return tool

    async def _audit(
        self, name: str, args: dict, decision: str, reason: str, ctx: ToolContext
    ) -> None:
        if self.services is None:
            return
        await self.services.audit.record(
            f"tool.{name}",
            actor=ctx.agent,
            target=str(args.get("path") or args.get("command") or args.get("query") or "")[:400],
            decision=decision,
            detail={"reason": reason, "arguments": _redact(args), "task_id": ctx.task_id},
        )


def _redact(args: dict[str, Any]) -> dict[str, Any]:
    sensitive = {"api_key", "token", "password", "secret", "content"}
    return {k: ("***" if k.lower() in sensitive else v) for k, v in args.items()}


def _dummy(tool: Tool) -> dict[str, Any]:
    """Placeholder arguments so registration does not run full validation."""
    properties = (tool.parameters or {}).get("properties", {})
    values: dict[str, Any] = {}
    for key, spec in properties.items():
        expected = spec.get("type")
        values[key] = {
            "string": "",
            "integer": 0,
            "number": 0.0,
            "boolean": False,
            "array": [],
            "object": {},
        }.get(expected, "")
    return values


__all__ = [
    "ApprovalTimeout",
    "Tool",
    "ToolContext",
    "ToolRegistry",
    "ToolResult",
]
