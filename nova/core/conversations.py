"""Conversation persistence."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select

from nova.core.errors import NotFoundError
from nova.db.models import Conversation, Message
from nova.db.session import Database


class ConversationRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(self, title: str = "New conversation") -> dict[str, Any]:
        async with self.db.session() as session:
            row = Conversation(title=title[:200])
            session.add(row)
            await session.flush()
            return self._serialize(row)

    async def list(self, limit: int = 50) -> list[dict[str, Any]]:
        async with self.db.session() as session:
            rows = (
                (await session.execute(select(Conversation).order_by(desc(Conversation.updated_at)).limit(limit)))
                .scalars()
                .all()
            )
            result = []
            for row in rows:
                data = self._serialize(row)
                messages = (
                    (
                        await session.execute(
                            select(Message)
                            .where(Message.conversation_id == row.id)
                            .order_by(desc(Message.created_at))
                            .limit(1)
                        )
                    )
                    .scalars()
                    .all()
                )
                data["preview"] = (messages[0].content[:160] if messages else "")
                result.append(data)
            return result

    async def get(self, conversation_id: str, *, message_limit: int = 200) -> dict[str, Any]:
        async with self.db.session() as session:
            row = await session.get(Conversation, conversation_id)
            if row is None:
                raise NotFoundError(f"No conversation with id {conversation_id}")
            messages = (
                (
                    await session.execute(
                        select(Message)
                        .where(Message.conversation_id == conversation_id)
                        .order_by(Message.created_at)
                        .limit(message_limit)
                    )
                )
                .scalars()
                .all()
            )
            data = self._serialize(row)
            data["messages"] = [self._serialize_message(m) for m in messages]
            return data

    async def ensure(self, conversation_id: str | None, *, title: str) -> dict[str, Any]:
        if conversation_id:
            try:
                return await self.get(conversation_id)
            except NotFoundError:
                pass
        return await self.create(title=title or "New conversation")

    async def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        *,
        meta: dict | None = None,
    ) -> dict[str, Any]:
        async with self.db.session() as session:
            conversation = await session.get(Conversation, conversation_id)
            if conversation is None:
                raise NotFoundError(f"No conversation with id {conversation_id}")
            message = Message(
                conversation_id=conversation_id, role=role, content=content, meta=meta or {}
            )
            session.add(message)
            conversation.updated_at = datetime.now(UTC)
            if conversation.title in ("New conversation", "") and role == "user":
                conversation.title = content.strip().replace("\n", " ")[:80] or "New conversation"
            await session.flush()
            return self._serialize_message(message)

    async def history(self, conversation_id: str, limit: int = 20) -> list[dict[str, str]]:
        async with self.db.session() as session:
            rows = (
                (
                    await session.execute(
                        select(Message)
                        .where(Message.conversation_id == conversation_id)
                        .order_by(desc(Message.created_at))
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )
        rows = list(reversed(rows))
        return [{"role": row.role, "content": row.content} for row in rows if row.role in ("user", "assistant")]

    async def rename(self, conversation_id: str, title: str) -> dict[str, Any]:
        async with self.db.session() as session:
            row = await session.get(Conversation, conversation_id)
            if row is None:
                raise NotFoundError(f"No conversation with id {conversation_id}")
            row.title = title[:200]
            row.updated_at = datetime.now(UTC)
            return self._serialize(row)

    async def delete(self, conversation_id: str) -> None:
        async with self.db.session() as session:
            row = await session.get(Conversation, conversation_id)
            if row is None:
                raise NotFoundError(f"No conversation with id {conversation_id}")
            await session.delete(row)

    @staticmethod
    def _serialize(row: Conversation) -> dict[str, Any]:
        return {
            "id": row.id,
            "title": row.title,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }

    @staticmethod
    def _serialize_message(row: Message) -> dict[str, Any]:
        return {
            "id": row.id,
            "conversation_id": row.conversation_id,
            "role": row.role,
            "content": row.content,
            "meta": row.meta or {},
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
