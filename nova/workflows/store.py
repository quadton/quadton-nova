"""Workflow persistence."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select

from nova.core.errors import NotFoundError
from nova.db.models import Workflow, WorkflowRun
from nova.db.session import Database


class WorkflowStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def list(self) -> list[dict[str, Any]]:
        async with self.db.session() as session:
            rows = (
                (await session.execute(select(Workflow).order_by(desc(Workflow.updated_at))))
                .scalars()
                .all()
            )
            return [self._serialize(row) for row in rows]

    async def get(self, workflow_id: str) -> dict[str, Any]:
        async with self.db.session() as session:
            row = await session.get(Workflow, workflow_id)
            if row is None:
                raise NotFoundError(f"No workflow with id {workflow_id}")
            return self._serialize(row)

    async def create(
        self, name: str, definition: dict[str, Any], *, description: str = "", enabled: bool = True
    ) -> dict[str, Any]:
        async with self.db.session() as session:
            row = Workflow(name=name, description=description, definition=definition, enabled=enabled)
            session.add(row)
            await session.flush()
            return self._serialize(row)

    async def update(self, workflow_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        async with self.db.session() as session:
            row = await session.get(Workflow, workflow_id)
            if row is None:
                raise NotFoundError(f"No workflow with id {workflow_id}")
            if "definition" in changes and changes["definition"] != row.definition:
                row.version += 1
            for field in ("name", "description", "definition", "enabled"):
                if field in changes and changes[field] is not None:
                    setattr(row, field, changes[field])
            row.updated_at = datetime.now(UTC)
            return self._serialize(row)

    async def delete(self, workflow_id: str) -> None:
        async with self.db.session() as session:
            row = await session.get(Workflow, workflow_id)
            if row is None:
                raise NotFoundError(f"No workflow with id {workflow_id}")
            await session.delete(row)

    async def record_run(self, workflow_id: str, run: dict[str, Any]) -> dict[str, Any]:
        async with self.db.session() as session:
            row = WorkflowRun(
                workflow_id=workflow_id,
                status=run["status"],
                trigger=run["trigger"],
                logs=run["logs"],
                error=run.get("error"),
                finished_at=datetime.now(UTC),
            )
            session.add(row)
            await session.flush()
            payload = self._serialize_run(row)
            payload["id"] = run.get("id", row.id)
            return payload

    async def runs(self, workflow_id: str, limit: int = 20) -> list[dict[str, Any]]:
        async with self.db.session() as session:
            rows = (
                (
                    await session.execute(
                        select(WorkflowRun)
                        .where(WorkflowRun.workflow_id == workflow_id)
                        .order_by(desc(WorkflowRun.started_at))
                        .limit(min(limit, 100))
                    )
                )
                .scalars()
                .all()
            )
            return [self._serialize_run(row) for row in rows]

    async def recent_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        async with self.db.session() as session:
            rows = (
                (
                    await session.execute(
                        select(WorkflowRun).order_by(desc(WorkflowRun.started_at)).limit(min(limit, 100))
                    )
                )
                .scalars()
                .all()
            )
            return [self._serialize_run(row) for row in rows]

    @staticmethod
    def _serialize(row: Workflow) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "definition": row.definition,
            "version": row.version,
            "enabled": row.enabled,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }

    @staticmethod
    def _serialize_run(row: WorkflowRun) -> dict[str, Any]:
        return {
            "id": row.id,
            "workflow_id": row.workflow_id,
            "status": row.status,
            "trigger": row.trigger,
            "logs": row.logs or [],
            "error": row.error,
            "started_at": row.started_at.isoformat() if row.started_at else None,
            "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        }
