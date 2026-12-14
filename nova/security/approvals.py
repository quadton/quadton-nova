"""Approval broker: pause a tool call until a human says yes or no."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from nova.core.errors import ApprovalTimeout, CancelledError
from nova.core.events import EventBus

Resolver = Callable[["ApprovalRequest", bool, str], Awaitable[None] | None]


@dataclass(slots=True)
class ApprovalRequest:
    id: str
    tool: str
    arguments: dict
    reason: str
    task_id: str | None = None
    conversation_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    future: asyncio.Future | None = field(default=None, repr=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "tool": self.tool,
            "arguments": self.arguments,
            "reason": self.reason,
            "task_id": self.task_id,
            "conversation_id": self.conversation_id,
            "created_at": self.created_at.isoformat(),
        }


class ApprovalBroker:
    def __init__(
        self,
        bus: EventBus,
        *,
        timeout: float = 600.0,
        on_request: Resolver | None = None,
        on_resolve: Resolver | None = None,
    ) -> None:
        self.bus = bus
        self.timeout = timeout
        self.on_request = on_request
        self.on_resolve = on_resolve
        self._pending: dict[str, ApprovalRequest] = {}

    def pending(self) -> list[ApprovalRequest]:
        return list(self._pending.values())

    async def request(
        self,
        tool: str,
        arguments: dict,
        reason: str,
        *,
        task_id: str | None = None,
        conversation_id: str | None = None,
    ) -> tuple[ApprovalRequest, asyncio.Future]:
        request = ApprovalRequest(
            id=uuid.uuid4().hex[:12],
            tool=tool,
            arguments=arguments,
            reason=reason,
            task_id=task_id,
            conversation_id=conversation_id,
        )
        request.future = asyncio.get_running_loop().create_future()
        self._pending[request.id] = request
        await self.bus.emit(
            "approval.requested",
            task_id=task_id,
            conversation_id=conversation_id,
            approval=request.to_dict(),
        )
        if self.on_request:
            result = self.on_request(request, True, "")
            if asyncio.iscoroutine(result):
                await result
        return request, request.future

    async def wait(self, request: ApprovalRequest, timeout: float | None = None) -> bool:
        assert request.future is not None
        try:
            return await asyncio.wait_for(asyncio.shield(request.future), timeout or self.timeout)
        except TimeoutError:
            self._pending.pop(request.id, None)
            await self.bus.emit("approval.timeout", approval_id=request.id)
            raise ApprovalTimeout(
                f"Approval for '{request.tool}' timed out after {timeout or self.timeout:.0f}s."
            ) from None

    async def resolve(self, approval_id: str, approved: bool, actor: str = "user") -> None:
        request = self._pending.pop(approval_id, None)
        if request is None:
            return
        if request.future and not request.future.done():
            request.future.set_result(bool(approved))
        await self.bus.emit(
            "approval.resolved",
            approval_id=approval_id,
            approved=bool(approved),
            tool=request.tool,
            actor=actor,
            task_id=request.task_id,
        )
        if self.on_resolve:
            result = self.on_resolve(request, bool(approved), actor)
            if asyncio.iscoroutine(result):
                await result

    async def deny_all(self) -> None:
        for approval_id in list(self._pending):
            await self.resolve(approval_id, False, actor="emergency-stop")

    def cancel(self, approval_id: str) -> None:
        request = self._pending.pop(approval_id, None)
        if request and request.future and not request.future.done():
            request.future.set_exception(CancelledError("Approval cancelled by the user."))
