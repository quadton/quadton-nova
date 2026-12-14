"""Provider seam: every model talks to NOVA through this small interface.

Interface contract for adapters:
  * `stream_chat` yields text deltas as they arrive.
  * Tool calls are yielded complete, once, on the final delta (never half a JSON blob).
  * Provider failures raise ProviderError. Do not retry inside the adapter.
  * Cancellation is cooperative: stop iterating and the HTTP request is closed.
"""

from __future__ import annotations

import abc
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

from nova.core.config import ProviderSettings
from nova.core.errors import ProviderError

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})

    def openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def anthropic(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters,
        }

    def gemini(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ChatMessage:
    role: Role
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None


@dataclass(slots=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def add(self, other: Usage) -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens


@dataclass(slots=True)
class ChatRequest:
    model: str
    messages: list[ChatMessage]
    tools: list[ToolSpec] = field(default_factory=list)
    temperature: float = 0.2
    max_tokens: int | None = 4096
    system: str | None = None


@dataclass(slots=True)
class Delta:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    usage: Usage | None = None

    @property
    def is_empty(self) -> bool:
        return not self.text and not self.tool_calls and not self.finish_reason and not self.usage


@dataclass(slots=True)
class HealthStatus:
    ok: bool
    provider: str
    message: str = ""
    latency_ms: int = 0


class Provider(abc.ABC):
    """One adapter per provider family."""

    kind: str = "base"

    def __init__(
        self,
        config: ProviderSettings,
        api_key: str | None = None,
        *,
        http_client: Any = None,
    ) -> None:
        self.config = config
        self.id = config.id
        self.api_key = api_key
        self._http = http_client
        if self.needs_key and not api_key:
            raise ProviderError(
                f"Provider {self.id} has no API key. Set {config.api_key_env or 'the key'}.",
                provider=self.id,
                retryable=False,
            )

    @property
    def needs_key(self) -> bool:  # pragma: no cover - overridden
        return True

    @property
    def models(self) -> list[str]:
        return list(self.config.models)

    @abc.abstractmethod
    def stream_chat(self, request: ChatRequest) -> AsyncIterator[Delta]:
        """Yield deltas for one completion."""

    async def health(self) -> HealthStatus:  # pragma: no cover - network
        return HealthStatus(ok=True, provider=self.id)

    async def close(self) -> None:
        client = getattr(self, "_http", None)
        if client is not None and getattr(client, "_nova_owned", False):
            await client.aclose()
            self._http = None
