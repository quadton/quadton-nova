"""Task state: creation, step tracking, cancellation and listing."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select

from nova.core.errors import NotFoundError
from nova.db.models import Task, TaskStep
from nova.db.session import Database


class TaskManager:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(
        self,
        *,
        request: str,
        conversation_id: str | None,
        title: str,
        intent: str,
    ) -> dict[str, Any]:
        async with self.db.session() as session:
            row = Task(
                request=request,
                conversation_id=conversation_id,
                title=title[:200],
                intent=intent,
                status="running",
            )
            session.add(row)
            await session.flush()
            return self._serialize(row)

    async def add_step(self, task_id: str, index: int, agent: str, title: str) -> dict[str, Any]:
        async with self.db.session() as session:
            row = TaskStep(
                task_id=task_id,
                index=index,
                agent=agent,
                title=title[:300],
                status="running",
                started_at=datetime.now(UTC),
            )
            session.add(row)
            await session.flush()
            return self._serialize_step(row)

    async def finish_step(
        self,
        step_id: str,
        *,
        status: str,
        output: str = "",
        error: str | None = None,
    ) -> None:
        async with self.db.session() as session:
            row = await session.get(TaskStep, step_id)
            if row is None:
                return
            row.status = status
            row.output = output[:50_000]
            row.error = error
            row.finished_at = datetime.now(UTC)

    async def finish(
        self,
        task_id: str,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error: str | None = None,
        plan: list[dict[str, Any]] | None = None,
    ) -> None:
        async with self.db.session() as session:
            row = await session.get(Task, task_id)
            if row is None:
                return
            row.status = status
            row.result = result or {}
            row.error = error
            row.updated_at = datetime.now(UTC)
            if plan is not None:
                row.plan = plan

    async def set_plan(self, task_id: str, plan: list[dict[str, Any]]) -> None:
        async with self.db.session() as session:
            row = await session.get(Task, task_id)
            if row is not None:
                row.plan = plan
                row.updated_at = datetime.now(UTC)

    async def get(self, task_id: str) -> dict[str, Any]:
        async with self.db.session() as session:
            row = await session.get(Task, task_id)
            if row is None:
                raise NotFoundError(f"No task with id {task_id}")
            steps = (
                (
                    await session.execute(
                        select(TaskStep).where(TaskStep.task_id == task_id).order_by(TaskStep.index)
                    )
                )
                .scalars()
                .all()
            )
            data = self._serialize(row)
            data["steps"] = [self._serialize_step(s) for s in steps]
            return data

    async def list(self, *, limit: int = 50, status: str | None = None) -> list[dict[str, Any]]:
        async with self.db.session() as session:
            stmt = select(Task).order_by(desc(Task.created_at)).limit(min(limit, 200))
            if status:
                stmt = stmt.where(Task.status == status)
            rows = (await session.execute(stmt)).scalars().all()
            return [self._serialize(row) for row in rows]

    async def active(self) -> list[dict[str, Any]]:
        return await self.list(status="running", limit=50)

    @staticmethod
    def _serialize(row: Task) -> dict[str, Any]:
        return {
            "id": row.id,
            "conversation_id": row.conversation_id,
            "title": row.title,
            "request": row.request,
            "intent": row.intent,
            "status": row.status,
            "plan": row.plan or [],
            "result": row.result or {},
            "error": row.error,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }

    @staticmethod
    def _serialize_step(row: TaskStep) -> dict[str, Any]:
        return {
            "id": row.id,
            "task_id": row.task_id,
            "index": row.index,
            "agent": row.agent,
            "title": row.title,
            "status": row.status,
            "output": row.output,
            "error": row.error,
            "started_at": row.started_at.isoformat() if row.started_at else None,
            "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        }
