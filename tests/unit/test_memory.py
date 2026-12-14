from __future__ import annotations

import pytest

from nova.core.errors import ToolError


async def test_memory_roundtrip_and_retrieval(services) -> None:
    memory = services.memory
    await memory.add("The user prefers dark mode and short answers.", kind="preference")
    await memory.add("Project NOVA uses FastAPI and SQLite.", kind="project")
    await memory.add("The user's dog is called Pixel.", kind="fact")

    hits = await memory.search("what does the user prefer", limit=2)
    assert hits
    assert any("dark mode" in hit["content"] for hit in hits)
    assert all(0 <= hit["score"] <= 1 for hit in hits)


async def test_memory_rejects_secrets(services) -> None:
    with pytest.raises(ToolError):
        await services.memory.add("OPENAI_API_KEY=sk-abcdefghijklmnopqrstuvwxyz123456")
    with pytest.raises(ToolError):
        await services.memory.add("password: hunter2hunter2")


async def test_memory_list_delete_clear(services) -> None:
    record = await services.memory.add("Temporary fact", kind="fact")
    rows = await services.memory.list()
    assert any(row["id"] == record["id"] for row in rows)
    assert await services.memory.delete(record["id"]) is True
    assert not any(row["id"] == record["id"] for row in await services.memory.list())
    await services.memory.add("Another fact")
    deleted = await services.memory.clear()
    assert deleted >= 1
    assert await services.memory.list() == []


async def test_memory_event_deduplicates(services) -> None:
    first = await services.memory.record_event("event", "Viewed the dashboard", source="test")
    second = await services.memory.record_event("event", "Viewed the dashboard", source="test")
    assert first is not None
    assert second is None


async def test_memory_context_for(services) -> None:
    await services.memory.add("The user's timezone is Europe/Berlin.", kind="preference")
    context = await services.memory.context_for("which timezone", limit=3)
    assert "Relevant memory" in context or context == ""
