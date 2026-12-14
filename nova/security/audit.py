"""Audit trail: every tool decision and result is recorded."""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, select

from nova.db.models import AuditLog
from nova.db.session import Database


class AuditLogger:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def record(
        self,
        action: str,
        *,
        actor: str = "user",
        target: str = "",
        decision: str = "allowed",
        detail: dict[str, Any] | None = None,
    ) -> None:
        async with self.db.session() as session:
            session.add(
                AuditLog(
                    actor=actor,
                    action=action,
                    target=target[:400],
                    decision=decision,
                    detail=detail or {},
                )
            )

    async def list(self, limit: int = 100, action: str | None = None) -> list[dict[str, Any]]:
        async with self.db.session() as session:
            stmt = select(AuditLog).order_by(desc(AuditLog.created_at)).limit(min(limit, 500))
            if action:
                stmt = stmt.where(AuditLog.action == action)
            rows = (await session.execute(stmt)).scalars().all()
            return [
                {
                    "id": row.id,
                    "actor": row.actor,
                    "action": row.action,
                    "target": row.target,
                    "decision": row.decision,
                    "detail": row.detail,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ]
