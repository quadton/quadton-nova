"""OpenAI-compatible adapters: OpenAI, OpenRouter, Ollama and compatible gateways."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from nova.core.errors import ProviderError
from nova.providers.base import (
    ChatMessage,
    ChatRequest,
    Delta,
    HealthStatus,
    Provider,
    ToolCall,
    Usage,
)
from nova.providers.http import iter_sse, post_json

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://127.0.0.1:11434/v1",
    "openai_compatible": "http://127.0.0.1:8080/v1",
}


def serialize_message(message: ChatMessage) -> dict[str, Any]:
    if message.role == "tool":
        return {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.content}
    payload: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        payload["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in message.tool_calls
        ]
    return payload


class OpenAICompatibleProvider(Provider):
    kind = "openai_compatible"

    @property
    def needs_key(self) -> bool:
        return self.kind != "ollama"

    @property
    def base_url(self) -> str:
        return (self.config.base_url or DEFAULT_BASE_URLS.get(self.kind, DEFAULT_BASE_URLS["openai"])).rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.kind == "openrouter":
            headers["HTTP-Referer"] = "https://github.com/genesis26s/quadton-nova"
            headers["X-Title"] = "QUADTON NOVA"
        return headers

    def _payload(self, request: ChatRequest, *, stream: bool) -> dict[str, Any]:
        messages = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages.extend(serialize_message(m) for m in request.messages)
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "temperature": request.temperature,
            "stream": stream,
        }
        if request.max_tokens:
            payload["max_tokens"] = request.max_tokens
        if request.tools:
            payload["tools"] = [tool.openai() for tool in request.tools]
            payload["tool_choice"] = "auto"
        if stream:
            payload["stream_options"] = {"include_usage": True}
        return payload

    async def stream_chat(self, request: ChatRequest) -> AsyncIterator[Delta]:
        client = self._http or httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=15.0))
        owned = self._http is None
        url = f"{self.base_url}/chat/completions"
        pending: dict[int, dict[str, Any]] = {}
        usage: Usage | None = None
        try:
            async with client.stream(
                "POST", url, headers=self._headers(), json=self._payload(request, stream=True)
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "replace")
                    raise ProviderError(
                        f"{self.id} returned HTTP {response.status_code}: {body[:400]}",
                        provider=self.id,
                        retryable=response.status_code >= 500 or response.status_code == 429,
                    )
                async for payload in iter_sse(response):
                    if payload == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("usage"):
                        raw = chunk["usage"]
                        usage = Usage(
                            prompt_tokens=int(raw.get("prompt_tokens") or 0),
                            completion_tokens=int(raw.get("completion_tokens") or 0),
                        )
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        text = delta.get("content") or ""
                        if text:
                            yield Delta(text=text)
                        for fragment in delta.get("tool_calls") or []:
                            index = int(fragment.get("index", 0))
                            slot = pending.setdefault(
                                index, {"id": "", "name": "", "arguments": ""}
                            )
                            if fragment.get("id"):
                                slot["id"] = fragment["id"]
                            function = fragment.get("function") or {}
                            if function.get("name"):
                                slot["name"] += function["name"]
                            if function.get("arguments"):
                                slot["arguments"] += function["arguments"]
                        if choice.get("finish_reason"):
                            yield Delta(finish_reason=choice["finish_reason"], usage=usage)
            if pending:
                calls = [
                    ToolCall(
                        id=slot["id"] or f"call_{index}",
                        name=slot["name"],
                        arguments=_parse_args(slot["arguments"]),
                    )
                    for index, slot in sorted(pending.items())
                    if slot["name"]
                ]
                if calls:
                    yield Delta(tool_calls=calls, usage=usage)
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.id} request failed: {exc}", provider=self.id) from exc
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
            ok = response.status_code < 500
            return HealthStatus(
                ok=ok,
                provider=self.id,
                message=f"HTTP {response.status_code}",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except httpx.HTTPError as exc:
            return HealthStatus(ok=False, provider=self.id, message=str(exc))
        finally:
            if owned:
                await client.aclose()

    async def list_models(self) -> list[str]:
        client = self._http or httpx.AsyncClient(timeout=10.0)
        owned = self._http is None
        try:
            data = await post_json(client, f"{self.base_url}/models", self._headers(), {})
            return [m.get("id", "") for m in data.get("data", []) if m.get("id")]
        except ProviderError:
            return self.models
        finally:
            if owned:
                await client.aclose()


def _parse_args(raw: str) -> dict[str, Any]:
    if not raw.strip():
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {"_raw": raw}
    return value if isinstance(value, dict) else {"value": value}


class OpenAIProvider(OpenAICompatibleProvider):
    kind = "openai"


class OpenRouterProvider(OpenAICompatibleProvider):
    kind = "openrouter"


class OllamaProvider(OpenAICompatibleProvider):
    kind = "ollama"
