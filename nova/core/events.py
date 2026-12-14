"""Event bus: the spine that connects the core, tools, API and UI.

Every observable thing that happens in NOVA is an Event. The API turns events
into SSE/WebSocket frames, the desktop UI renders them, and tests assert on them.
"""

from __future__ import annotations

import asyncio
import fnmatch
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class Event:
    type: str
    data: dict[str, Any] = field(default_factory=dict)
    task_id: str | None = None
    conversation_id: str | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    ts: datetime = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "data": self.data,
            "task_id": self.task_id,
            "conversation_id": self.conversation_id,
            "ts": self.ts.isoformat(),
        }


Handler = Callable[[Event], Awaitable[None] | None]


class EventBus:
    """Async pub/sub with glob patterns and a small replay history.

    Handlers may be sync or async. A failing handler never breaks the publisher:
    errors are collected in `last_errors` so the UI can surface them.
    """

    def __init__(self, history: int = 200) -> None:
        self._handlers: list[tuple[str, Handler, asyncio.AbstractEventLoop | None]] = []
        self._history: deque[Event] = deque(maxlen=history)
        self._queues: set[asyncio.Queue[Event]] = set()
        self.last_errors: list[str] = []

    def subscribe(self, pattern: str, handler: Handler) -> Callable[[], None]:
        entry = (pattern, handler, _current_loop())
        self._handlers.append(entry)

        def unsubscribe() -> None:
            try:
                self._handlers.remove(entry)
            except ValueError:
                pass

        return unsubscribe

    def subscribe_queue(self, pattern: str = "*") -> tuple[asyncio.Queue[Event], Callable[[], None]]:
        """Create a queue that receives matching events. Used by SSE and WebSockets."""
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=1000)
        self._queues.add(queue)

        def handler(event: Event) -> None:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # Drop the oldest frame rather than stall the publisher.
                try:
                    queue.get_nowait()
                    queue.put_nowait(event)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass

        unsubscribe = self.subscribe(pattern, handler)

        def close() -> None:
            unsubscribe()
            self._queues.discard(queue)

        return queue, close

    async def publish(self, event: Event) -> Event:
        self._history.append(event)
        for pattern, handler, loop in list(self._handlers):
            if not fnmatch.fnmatch(event.type, pattern):
                continue
            try:
                result = handler(event)
                if asyncio.iscoroutine(result):
                    if loop is not None and loop.is_running() and loop is not asyncio.get_running_loop():
                        asyncio.run_coroutine_threadsafe(result, loop)
                    else:
                        await result
            except Exception as exc:  # noqa: BLE001 - handlers must never break the bus
                self.last_errors.append(f"{event.type}: {exc}")
                self.last_errors = self.last_errors[-20:]
        return event

    async def emit(self, type: str, **data: Any) -> Event:
        task_id = data.pop("task_id", None)
        conversation_id = data.pop("conversation_id", None)
        return await self.publish(
            Event(type=type, data=data, task_id=task_id, conversation_id=conversation_id)
        )

    def history(self, pattern: str = "*", limit: int = 100) -> list[Event]:
        return [e for e in self._history if fnmatch.fnmatch(e.type, pattern)][-limit:]


def _current_loop() -> asyncio.AbstractEventLoop | None:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None
