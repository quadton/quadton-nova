"""Persistent memory with hybrid retrieval and privacy controls."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, desc, select

from nova.core.errors import NotFoundError, ToolError
from nova.db.models import MemoryRecord
from nova.db.session import Database
from nova.memory.embedder import HashingEmbedder, cosine

SECRET_PATTERNS = [
    re.compile(r"\b(sk|rk)-[A-Za-z0-9]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"(?i)\b(api[_-]?key|password|secret|token)\s*[:=]\s*\S{8,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]

KINDS = {"fact", "preference", "project", "conversation", "task", "research", "event"}


class MemoryStore:
    def __init__(self, db: Database, *, embedder: HashingEmbedder | None = None) -> None:
        self.db = db
        self.embedder = embedder or HashingEmbedder()

    @staticmethod
    def looks_secret(content: str) -> bool:
        return any(pattern.search(content) for pattern in SECRET_PATTERNS)

    async def add(
        self,
        content: str,
        *,
        kind: str = "fact",
        tags: list[str] | None = None,
        source: str | None = None,
        importance: float = 0.5,
    ) -> dict[str, Any]:
        text = content.strip()
        if not text:
            raise ToolError("Cannot save an empty memory")
        if self.looks_secret(text):
            raise ToolError(
                "Refusing to store what looks like a credential. Secrets belong in the environment, not in memory."
            )
        if kind not in KINDS:
            kind = "fact"
        record = MemoryRecord(
            kind=kind,
            content=text[:8000],
            tags=tags or [],
            source=source,
            importance=max(0.0, min(float(importance), 1.0)),
            embedding=self.embedder.embed(text),
        )
        async with self.db.session() as session:
            session.add(record)
        return self._serialize(record)

    async def record_event(self, kind: str, content: str, *, source: str | None = None) -> dict | None:
        """Low-importance episodic memory with de-duplication inside 10 minutes."""
        if self.looks_secret(content):
            return None
        cutoff = datetime.now(UTC) - timedelta(minutes=10)
        async with self.db.session() as session:
            stmt = (
                select(MemoryRecord)
                .where(MemoryRecord.kind == kind, MemoryRecord.content == content[:8000])
                .order_by(desc(MemoryRecord.created_at))
                .limit(1)
            )
            existing = (await session.execute(stmt)).scalar_one_or_none()
            if existing is not None:
                created = existing.created_at
                if created.tzinfo is None:
                    created = created.replace(tzinfo=UTC)
                if created >= cutoff:
                    return None
        return await self.add(content, kind=kind, source=source, importance=0.2)

    async def search(self, query: str, *, limit: int = 8, kinds: list[str] | None = None) -> list[dict]:
        text = query.strip()
        if not text:
            return []
        async with self.db.session() as session:
            stmt = select(MemoryRecord).order_by(desc(MemoryRecord.created_at)).limit(1000)
            if kinds:
                stmt = stmt.where(MemoryRecord.kind.in_(kinds))
            rows = (await session.execute(stmt)).scalars().all()
        query_embedding = self.embedder.embed(text)
        query_terms = {t for t in re.findall(r"[a-z0-9_]{2,}", text.lower())}
        scored: list[tuple[float, MemoryRecord]] = []
        now = datetime.now(UTC)
        for row in rows:
            content_lower = row.content.lower()
            overlap = (
                len(query_terms & set(re.findall(r"[a-z0-9_]{2,}", content_lower))) / len(query_terms)
                if query_terms
                else 0.0
            )
            similarity = cosine(query_embedding, list(row.embedding or []))
            created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC)
            age_days = max((now - created).total_seconds() / 86400.0, 0.0)
            recency = 1.0 / (1.0 + age_days / 30.0)
            score = 0.55 * overlap + 0.3 * max(similarity, 0.0) + 0.1 * row.importance + 0.05 * recency
            if score > 0.03 or overlap > 0:
                scored.append((score, row))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        results = []
        for score, row in scored[:limit]:
            payload = self._serialize(row)
            payload["score"] = round(score, 3)
            results.append(payload)
        return results

    async def list(self, *, limit: int = 100, kind: str | None = None) -> list[dict]:
        async with self.db.session() as session:
            stmt = select(MemoryRecord).order_by(desc(MemoryRecord.created_at)).limit(min(limit, 500))
            if kind:
                stmt = stmt.where(MemoryRecord.kind == kind)
            rows = (await session.execute(stmt)).scalars().all()
            return [self._serialize(row) for row in rows]

    async def delete(self, memory_id: str) -> bool:
        async with self.db.session() as session:
            record = await session.get(MemoryRecord, memory_id)
            if record is None:
                raise NotFoundError(f"No memory with id {memory_id}")
            await session.delete(record)
            return True

    async def clear(self, *, kind: str | None = None) -> int:
        async with self.db.session() as session:
            stmt = delete(MemoryRecord)
            if kind:
                stmt = stmt.where(MemoryRecord.kind == kind)
            result = await session.execute(stmt)
            return int(result.rowcount or 0)

    async def context_for(self, query: str, *, limit: int = 5) -> str:
        hits = await self.search(query, limit=limit)
        if not hits:
            return ""
        lines = [f"- ({hit['kind']}) {hit['content'][:400]}" for hit in hits]
        return "Relevant memory:\n" + "\n".join(lines)

    @staticmethod
    def _serialize(row: MemoryRecord) -> dict[str, Any]:
        return {
            "id": row.id,
            "kind": row.kind,
            "content": row.content,
            "tags": row.tags or [],
            "source": row.source,
            "importance": row.importance,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
