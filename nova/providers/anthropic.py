"""Anthropic Messages API adapter."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from nova.core.errors import ProviderError
from nova.providers.base import (
    ChatRequest,
    Delta,
    HealthStatus,
    Provider,
    ToolCall,
    Usage,
)
from nova.providers.http import iter_sse

API_VERSION = "2023-06-01"


class AnthropicProvider(Provider):
    kind = "anthropic"

    @property
    def needs_key(self) -> bool:
        return True

    @property
    def base_url(self) -> str:
        return (self.config.base_url or "https://api.anthropic.com/v1").rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {
            "content-type": "application/json",
            "x-api-key": self.api_key or "",
            "anthropic-version": API_VERSION,
        }

    def _payload(self, request: ChatRequest) -> dict[str, Any]:
        system = request.system
        messages: list[dict[str, Any]] = []
        for message in request.messages:
            if message.role == "system":
                system = f"{system}\n\n{message.content}" if system else message.content
            elif message.role == "tool":
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": message.tool_call_id,
                                "content": message.content,
                            }
                        ],
                    }
                )
            elif message.role == "assistant":
                blocks: list[dict[str, Any]] = []
                if message.content:
                    blocks.append({"type": "text", "text": message.content})
                for call in message.tool_calls:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": call.id,
                            "name": call.name,
                            "input": call.arguments,
                        }
                    )
                messages.append({"role": "assistant", "content": blocks or message.content})
            else:
                messages.append({"role": "user", "content": message.content})
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "max_tokens": request.max_tokens or 4096,
            "temperature": request.temperature,
            "stream": True,
        }
        if system:
            payload["system"] = system
        if request.tools:
            payload["tools"] = [tool.anthropic() for tool in request.tools]
        return payload

    async def stream_chat(self, request: ChatRequest) -> AsyncIterator[Delta]:
        client = self._http or httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=15.0))
        owned = self._http is None
        calls: list[dict[str, Any]] = []
        usage: Usage | None = None
        try:
            async with client.stream(
                "POST",
                f"{self.base_url}/messages",
                headers=self._headers(),
                json=self._payload(request),
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "replace")
                    raise ProviderError(
                        f"anthropic returned HTTP {response.status_code}: {body[:400]}",
                        provider=self.id,
                        retryable=response.status_code >= 500 or response.status_code == 429,
                    )
                async for payload in iter_sse(response):
                    try:
                        event = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    kind = event.get("type")
                    if kind == "message_start":
                        raw = (event.get("message") or {}).get("usage") or {}
                        usage = Usage(
                            prompt_tokens=int(raw.get("input_tokens") or 0),
                            completion_tokens=int(raw.get("output_tokens") or 0),
                        )
                    elif kind == "content_block_start":
                        block = event.get("content_block") or {}
                        if block.get("type") == "tool_use":
                            calls.append(
                                {
                                    "id": block.get("id", ""),
                                    "name": block.get("name", ""),
                                    "json": "",
                                }
                            )
                    elif kind == "content_block_delta":
                        delta = event.get("delta") or {}
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield Delta(text=delta["text"])
                        elif delta.get("type") == "input_json_delta" and calls:
                            calls[-1]["json"] += delta.get("partial_json") or ""
                    elif kind == "message_delta":
                        raw = event.get("usage") or {}
                        if usage is None:
                            usage = Usage()
                        usage.completion_tokens += int(raw.get("output_tokens") or 0)
                        yield Delta(finish_reason=(event.get("delta") or {}).get("stop_reason"))
            tool_calls: list[ToolCall] = []
            for call in calls:
                tool_calls.append(
                    ToolCall(id=call["id"], name=call["name"], arguments=_parse(call["json"]))
                )
            if tool_calls:
                yield Delta(tool_calls=tool_calls, usage=usage)
            elif usage:
                yield Delta(usage=usage)
        except httpx.HTTPError as exc:
            raise ProviderError(f"anthropic request failed: {exc}", provider=self.id) from exc
        finally:
            if owned:
                await client.aclose()

    async def health(self) -> HealthStatus:
        import time

        started = time.perf_counter()
        client = self._http or httpx.AsyncClient(timeout=10.0)
        owned = self._http is None
        try:
            response = await client.get(f"{self.base_url}/models", headers=self._headers())
            return HealthStatus(
                ok=response.status_code < 500,
                provider=self.id,
                message=f"HTTP {response.status_code}",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except httpx.HTTPError as exc:
            return HealthStatus(ok=False, provider=self.id, message=str(exc))
        finally:
            if owned:
                await client.aclose()


def _parse(raw: str) -> dict[str, Any]:
    if not raw.strip():
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {"_raw": raw}
    return value if isinstance(value, dict) else {"value": value}
