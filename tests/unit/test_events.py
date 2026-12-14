from __future__ import annotations

import pytest

from nova.core.events import Event, EventBus


async def test_publish_and_patterns() -> None:
    bus = EventBus()
    seen: list[str] = []

    bus.subscribe("task.*", lambda event: seen.append(event.type))
    await bus.emit("task.started", task_id="t1")
    await bus.emit("tool.finished", tool="fs_read")
    await bus.emit("task.finished", task_id="t1")

    assert seen == ["task.started", "task.finished"]
    assert [e.type for e in bus.history("task.*")] == ["task.started", "task.finished"]


async def test_async_handler_and_isolated_failures() -> None:
    bus = EventBus()
    received: list[dict] = []

    async def ok(event: Event) -> None:
        received.append(event.data)

    def broken(event: Event) -> None:
        raise RuntimeError("handler exploded")

    bus.subscribe("*", broken)
    bus.subscribe("*", ok)
    await bus.emit("hello", value=1)
    assert received == [{"value": 1}]
    assert bus.last_errors and "handler exploded" in bus.last_errors[0]


async def test_queue_receives_and_closes() -> None:
    bus = EventBus()
    queue, close = bus.subscribe_queue("task.*")
    await bus.emit("task.created", task_id="x")
    event = await queue.get()
    assert event.type == "task.created"
    close()
    await bus.emit("task.created", task_id="y")
    assert queue.empty()


def test_event_serialization() -> None:
    event = Event(type="x", data={"a": 1}, task_id="t")
    payload = event.to_dict()
    assert payload["type"] == "x"
    assert payload["task_id"] == "t"
    assert isinstance(payload["ts"], str)


@pytest.mark.asyncio
async def test_history_limit() -> None:
    bus = EventBus(history=3)
    for index in range(5):
        await bus.emit("tick", index=index)
    history = bus.history("*")
    assert [e.data["index"] for e in history] == [2, 3, 4]
