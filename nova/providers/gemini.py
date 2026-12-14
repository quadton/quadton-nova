"""Google Gemini adapter (streaming generateContent)."""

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

DEFAULT_BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(Provider):
    kind = "gemini"

    @property
    def needs_key(self) -> bool:
        return True

    @property
    def base_url(self) -> str:
        return (self.config.base_url or DEFAULT_BASE).rstrip("/")

    def _payload(self, request: ChatRequest) -> dict[str, Any]:
        system = request.system or ""
        contents: list[dict[str, Any]] = []
        for message in request.messages:
            if message.role == "system":
                system = f"{system}\n\n{message.content}" if system else message.content
            elif message.role == "tool":
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": message.name or "tool",
                                    "response": {"result": message.content},
                                }
                            }
                        ],
                    }
                )
            elif message.role == "assistant":
                parts: list[dict[str, Any]] = []
                if message.content:
                    parts.append({"text": message.content})
                for call in message.tool_calls:
                    parts.append(
                        {"functionCall": {"name": call.name, "args": call.arguments}}
                    )
                contents.append({"role": "model", "parts": parts or [{"text": ""}]})
            else:
                contents.append({"role": "user", "parts": [{"text": message.content}]})
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.temperature,
                **({"maxOutputTokens": request.max_tokens} if request.max_tokens else {}),
            },
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if request.tools:
            payload["tools"] = [{"functionDeclarations": [t.gemini() for t in request.tools]}]
        return payload

    async def stream_chat(self, request: ChatRequest) -> AsyncIterator[Delta]:
        client = self._http or httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=15.0))
        owned = self._http is None
        usage: Usage | None = None
        tool_calls: list[ToolCall] = []
        url = f"{self.base_url}/models/{request.model}:streamGenerateContent?alt=sse"
        try:
            async with client.stream(
                "POST",
                url,
                headers={"content-type": "application/json", "x-goog-api-key": self.api_key or ""},
                json=self._payload(request),
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "replace")
                    raise ProviderError(
                        f"gemini returned HTTP {response.status_code}: {body[:400]}",
                        provider=self.id,
                        retryable=response.status_code >= 500 or response.status_code == 429,
                    )
                async for payload in iter_sse(response):
                    try:
                        event = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    meta = event.get("usageMetadata")
                    if meta:
                        usage = Usage(
                            prompt_tokens=int(meta.get("promptTokenCount") or 0),
                            completion_tokens=int(meta.get("candidatesTokenCount") or 0),
                        )
                    for candidate in event.get("candidates") or []:
                        for part in (candidate.get("content") or {}).get("parts") or []:
                            if part.get("text"):
                                yield Delta(text=part["text"])
                            call = part.get("functionCall")
                            if call:
                                tool_calls.append(
                                    ToolCall(
                                        id=f"call_{len(tool_calls)}_{call.get('name','')}",
                                        name=call.get("name", ""),
                                        arguments=call.get("args") or {},
                                    )
                                )
                        if candidate.get("finishReason"):
                            yield Delta(
                                finish_reason=str(candidate["finishReason"]).lower(), usage=usage
                            )
            if tool_calls:
                yield Delta(tool_calls=tool_calls, usage=usage)
            elif usage:
                yield Delta(usage=usage)
        except httpx.HTTPError as exc:
            raise ProviderError(f"gemini request failed: {exc}", provider=self.id) from exc
        finally:
            if owned:
                await client.aclose()

    async def health(self) -> HealthStatus:
        import time

        started = time.perf_counter()
        client = self._http or httpx.AsyncClient(timeout=10.0)
        owned = self._http is None
        try:
            response = await client.get(
                f"{self.base_url}/models",
                headers={"x-goog-api-key": self.api_key or ""},
            )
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
