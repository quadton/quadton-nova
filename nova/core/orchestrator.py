"""NOVA Core: request interpretation, planning, delegation, verification and reporting."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

from nova.agents.base import AgentContext
from nova.core.errors import CancelledError, NovaError
from nova.core.intent import Intent, IntentResult, detect
from nova.core.planner import Planner, PlanStep

MAX_ATTACHMENT_CHARS = 20_000


@dataclass
class ChatInput:
    message: str
    conversation_id: str | None = None
    agent: str | None = None
    attachments: list[str] = field(default_factory=list)
    title: str | None = None
    model: str | None = None


class NovaCore:
    def __init__(self, services: Any) -> None:
        self.services = services
        self.planner = Planner(services)
        self._running: dict[str, asyncio.Task] = {}
        self._cancel: dict[str, asyncio.Event] = {}
        self._completion: dict[str, asyncio.Event] = {}

    # ---- public API ------------------------------------------------------
    async def submit(self, payload: ChatInput) -> dict[str, Any]:
        if not payload.message.strip():
            raise NovaError("The message is empty")
        services = self.services
        intent = self._intent(payload)
        conversation = await services.conversations.ensure(
            payload.conversation_id, title=payload.title or payload.message[:80]
        )
        task = await services.tasks.create(
            request=payload.message,
            conversation_id=conversation["id"],
            title=payload.title or payload.message[:80] or "Task",
            intent=intent.intent.value,
        )
        await services.bus.emit(
            "task.created",
            task_id=task["id"],
            conversation_id=conversation["id"],
            task=task,
            intent=intent.intent.value,
            agent=intent.agent,
            confidence=intent.confidence,
        )
        cancel = asyncio.Event()
        completion = asyncio.Event()
        self._cancel[task["id"]] = cancel
        self._completion[task["id"]] = completion
        runner = asyncio.create_task(
            self._run(task, conversation, payload, intent, cancel, completion)
        )
        self._running[task["id"]] = runner
        return {
            "task_id": task["id"],
            "conversation_id": conversation["id"],
            "intent": intent.intent.value,
            "agent": intent.agent,
        }

    async def chat(self, payload: ChatInput, timeout: float = 1800.0) -> dict[str, Any]:
        started = await self.submit(payload)
        completion = self._completion.get(started["task_id"])
        if completion is not None:
            try:
                await asyncio.wait_for(completion.wait(), timeout=timeout)
            except TimeoutError:
                await self.cancel(started["task_id"])
        task = await self.services.tasks.get(started["task_id"])
        task["content"] = task.get("result", {}).get("content", "")
        return task

    async def run_agent_once(
        self, agent_name: str, task: str, *, conversation_id: str | None = None
    ) -> dict[str, Any]:
        agent = self.services.agents.get(agent_name)
        result = await agent.run(
            task,
            AgentContext(conversation_id=conversation_id),
            emit=lambda type_, data: self.services.bus.emit(
                type_, conversation_id=conversation_id, **data
            ),
        )
        return result.to_dict()

    async def cancel(self, task_id: str) -> bool:
        event = self._cancel.get(task_id)
        if event is None:
            return False
        event.set()
        await self.services.bus.emit(
            "task.cancelling", task_id=task_id, conversation_id=self._task_conversation.get(task_id)
        )
        runner = self._running.get(task_id)
        if runner is not None and not runner.done():
            # Stop in-flight model calls too, not just between steps.
            runner.cancel()
        return True

    async def cancel_all(self) -> int:
        count = 0
        for event in list(self._cancel.values()):
            event.set()
            count += 1
        for runner in list(self._running.values()):
            if not runner.done():
                runner.cancel()
        await self.services.approvals.deny_all()
        return count

    async def shutdown(self) -> None:
        for event in self._cancel.values():
            event.set()
        for runner in list(self._running.values()):
            runner.cancel()
        self._running.clear()

    def active_tasks(self) -> list[dict[str, Any]]:
        return [
            {"task_id": task_id, "running": not runner.done()}
            for task_id, runner in self._running.items()
            if not runner.done()
        ]

    # ---- internals -------------------------------------------------------
    def _intent(self, payload: ChatInput) -> IntentResult:
        if payload.agent:
            intent_map = {
                "coding": Intent.CODING,
                "research": Intent.RESEARCH,
                "files": Intent.FILES,
                "automation": Intent.AUTOMATION,
                "workflow": Intent.WORKFLOW,
                "reviewer": Intent.CODING,
                "optimizer": Intent.SYSTEM,
                "assistant": Intent.CHAT,
            }
            return IntentResult(intent_map.get(payload.agent, Intent.CHAT), payload.agent, 1.0, ["explicit"])
        return detect(payload.message)

    async def _emit(self, task: dict[str, Any], type_: str, **data: Any) -> None:
        await self.services.bus.emit(
            type_, task_id=task["id"], conversation_id=task.get("conversation_id"), **data
        )

    async def _run(
        self,
        task: dict[str, Any],
        conversation: dict[str, Any],
        payload: ChatInput,
        intent: IntentResult,
        cancel: asyncio.Event,
        completion: asyncio.Event,
    ) -> None:
        services = self.services
        self._task_conversation = getattr(self, "_task_conversation", {})
        self._task_conversation[task["id"]] = conversation["id"]
        started = time.perf_counter()
        await self._emit(task, "task.started", title=task["title"], intent=intent.intent.value)
        try:
            user_message = await services.conversations.add_message(
                conversation["id"], "user", payload.message, meta={"attachments": payload.attachments}
            )
            await self._emit(task, "message.created", message=user_message)
            history = await services.conversations.history(conversation["id"], limit=16)
            # Drop the message we just stored: the agent receives it separately.
            history = [h for h in history if h["content"] != payload.message][-12:]
            memory_context = ""
            try:
                memory_context = await services.memory.context_for(payload.message, limit=4)
            except Exception:  # noqa: BLE001 - memory must never block a task
                memory_context = ""
            attachments_text = self._read_attachments(payload.attachments)

            plan = await self.planner.plan(
                payload.message, intent.intent, agent=intent.agent, history=history
            )
            plan = self._apply_attachments(plan, attachments_text)
            if payload.model:
                for step in plan:
                    step.instruction = step.instruction
            await services.tasks.set_plan(task["id"], [s.to_dict() for s in plan])
            await self._emit(task, "plan.created", plan=[s.to_dict() for s in plan])

            outputs: list[str] = []
            error: str | None = None
            sub_results: list[dict[str, Any]] = []
            for step in plan:
                if cancel.is_set():
                    raise CancelledError("Task cancelled by the user.")
                step_row = await services.tasks.add_step(task["id"], step.index, step.agent, step.title)
                await self._emit(
                    task,
                    "step.started",
                    step=step_row,
                    agent=step.agent,
                    title=step.title,
                    index=step.index,
                )
                instruction = step.instruction
                if outputs:
                    previous = "\n\n".join(outputs)[-4000:]
                    instruction = f"{instruction}\n\nWork already completed:\n{previous}"
                agent = services.agents.get(step.agent)

                async def emit(type_: str, data: dict[str, Any], _task=task) -> None:
                    await self._emit(_task, type_, **data)

                result = await agent.run(
                    instruction,
                    AgentContext(
                        task_id=task["id"],
                        conversation_id=conversation["id"],
                        cancel_event=cancel,
                        memory_context=memory_context,
                        extra={"model": payload.model} if payload.model else {},
                    ),
                    emit=emit,
                    history=history if step.index == 0 else [],
                )
                status = "completed" if not result.error else "failed"
                await services.tasks.finish_step(
                    step_row["id"],
                    status=status,
                    output=result.content,
                    error=result.error,
                )
                await self._emit(
                    task,
                    "step.finished",
                    step_id=step_row["id"],
                    agent=step.agent,
                    status=status,
                    content=result.content[:4000],
                    error=result.error,
                )
                if result.content.strip():
                    outputs.append(f"### {step.title}\n{result.content.strip()}")
                sub_results.append(result.to_dict())
                await services.bus.emit(
                    "agent.finished",
                    task_id=task["id"],
                    conversation_id=conversation["id"],
                    agent=step.agent,
                    steps=result.steps,
                    stopped_reason=result.stopped_reason,
                    error=result.error,
                )
                if result.error and result.stopped_reason == "provider_error":
                    error = result.error
                    break

            if error is None and not outputs:
                error = (
                    "No AI provider produced an answer. Configure a provider and API key in "
                    "Settings → AI providers."
                )
            if error:
                final_text = (
                    f"I could not complete this task: {error}"
                    if not outputs
                    else "\n\n".join(outputs) + f"\n\n**Blocked:** {error}"
                )
                message = await services.conversations.add_message(
                    conversation["id"],
                    "assistant",
                    final_text,
                    meta={"task_id": task["id"], "status": "failed", "error": error},
                )
                await services.tasks.finish(
                    task["id"], status="failed", result={"content": final_text}, error=error
                )
                await self._emit(task, "task.finished", status="failed", error=error, message=message)
                return

            final_text = "\n\n".join(outputs).strip()
            duration = int(time.perf_counter() - started)
            message = await services.conversations.add_message(
                conversation["id"],
                "assistant",
                final_text,
                meta={"task_id": task["id"], "steps": sub_results, "duration_ms": duration * 1000},
            )
            result_payload = {
                "content": final_text,
                "message_id": message["id"],
                "steps": sub_results,
                "duration_ms": duration * 1000,
            }
            await services.tasks.finish(task["id"], status="completed", result=result_payload)
            await self._emit(task, "task.finished", status="completed", message=message, result=result_payload)
            try:
                await services.memory.record_event(
                    "task", f"Task: {payload.message[:180]} → {final_text[:180]}", source="core"
                )
            except Exception:  # noqa: BLE001
                pass
        except CancelledError as exc:
            await services.tasks.finish(task["id"], status="cancelled", error=exc.message)
            await self._emit(task, "task.finished", status="cancelled", error=exc.message)
        except NovaError as exc:
            await services.tasks.finish(task["id"], status="failed", error=exc.message)
            await self._emit(task, "task.finished", status="failed", error=exc.message)
        except asyncio.CancelledError:
            await services.tasks.finish(task["id"], status="cancelled", error="Cancelled")
            raise
        except Exception as exc:  # noqa: BLE001 - the core must always report
            await services.tasks.finish(
                task["id"], status="failed", error=f"{type(exc).__name__}: {exc}"
            )
            await self._emit(task, "task.finished", status="failed", error=f"{type(exc).__name__}: {exc}")
        finally:
            self._cancel.pop(task["id"], None)
            runner = self._running.pop(task["id"], None)
            if runner is not None and runner is not asyncio.current_task():
                runner.cancel()
            completion.set()
            self._completion.pop(task["id"], None)
            self._task_conversation.pop(task["id"], None)

    def _read_attachments(self, paths: list[str]) -> str:
        if not paths:
            return ""
        services = self.services
        chunks: list[str] = []
        for raw in paths[:6]:
            try:
                path = services.policy.guard_path(raw, must_exist=True)
                if not path.is_file():
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")[:MAX_ATTACHMENT_CHARS]
                chunks.append(f"--- {path.name} ---\n{text}")
            except Exception as exc:  # noqa: BLE001
                chunks.append(f"--- {raw} (not attached: {exc}) ---")
        return "\n\n".join(chunks)

    @staticmethod
    def _apply_attachments(plan: list[PlanStep], attachments: str) -> list[PlanStep]:
        if not attachments or not plan:
            return plan
        first = plan[0]
        plan[0] = PlanStep(
            index=first.index,
            title=first.title,
            agent=first.agent,
            instruction=f"{first.instruction}\n\nAttached files:\n{attachments}",
        )
        return plan
