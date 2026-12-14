from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from nova.core.config import ProviderSettings
from nova.core.errors import NoProviderError, ProviderError
from nova.providers.anthropic import AnthropicProvider
from nova.providers.base import ChatMessage, ChatRequest, Delta, ToolCall, ToolSpec
from nova.providers.gemini import GeminiProvider
from nova.providers.openai_compatible import OpenAICompatibleProvider
from nova.providers.registry import ProviderRegistry


def sse(*payloads: dict[str, Any]) -> bytes:
    body = "".join(f"data: {json.dumps(payload)}\n\n" for payload in payloads)
    return (body + "data: [DONE]\n\n").encode()


@pytest.mark.asyncio
async def test_openai_compatible_streams_text_and_tools() -> None:
    body = sse(
        {"choices": [{"delta": {"content": "Hel"}}]},
        {"choices": [{"delta": {"content": "lo"}}]},
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "function": {"name": "fs_read", "arguments": '{"path":'},
                            }
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {"index": 0, "function": {"arguments": ' "README.md"}'}}
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        },
        {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        assert request.headers["authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["stream"] is True
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = OpenAICompatibleProvider(
            ProviderSettings(id="openai", kind="openai", models=["gpt-test"]),
            api_key="test-key",
            http_client=client,
        )
        deltas = [
            delta
            async for delta in provider.stream_chat(
                ChatRequest(
                    model="gpt-test",
                    messages=[ChatMessage(role="user", content="read it")],
                    tools=[ToolSpec(name="fs_read", description="read", parameters={"type": "object"})],
                )
            )
        ]
    text = "".join(delta.text for delta in deltas)
    calls = [call for delta in deltas for call in delta.tool_calls]
    assert text == "Hello"
    assert calls == [ToolCall(id="call_1", name="fs_read", arguments={"path": "README.md"})]
    assert any(delta.usage and delta.usage.total == 15 for delta in deltas)


@pytest.mark.asyncio
async def test_openai_error_is_provider_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleProvider(
            ProviderSettings(id="openai", kind="openai", models=["x"]),
            api_key="k",
            http_client=client,
        )
        with pytest.raises(ProviderError):
            async for _ in provider.stream_chat(
                ChatRequest(model="x", messages=[ChatMessage(role="user", content="hi")])
            ):
                pass


@pytest.mark.asyncio
async def test_anthropic_stream_parses_tool_use() -> None:
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 7, "output_tokens": 0}}},
        {"type": "content_block_start", "content_block": {"type": "text"}},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Checking."}},
        {
            "type": "content_block_start",
            "content_block": {"type": "tool_use", "id": "toolu_1", "name": "git_status"},
        },
        {"type": "content_block_delta", "delta": {"type": "input_json_delta", "partial_json": '{"repo":'}},
        {"type": "content_block_delta", "delta": {"type": "input_json_delta", "partial_json": ' "."}'}},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 12}},
    ]
    body = "".join(f"event: x\ndata: {json.dumps(event)}\n\n" for event in events).encode()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == "anthropic-key"
        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["messages"][0]["role"] == "user"
        return httpx.Response(200, content=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = AnthropicProvider(
            ProviderSettings(id="anthropic", kind="anthropic", models=["claude"]),
            api_key="anthropic-key",
            http_client=client,
        )
        deltas = [
            delta
            async for delta in provider.stream_chat(
                ChatRequest(
                    model="claude",
                    messages=[ChatMessage(role="user", content="status?")],
                    tools=[ToolSpec(name="git_status", description="status")],
                )
            )
        ]
    assert "".join(d.text for d in deltas) == "Checking."
    calls = [call for d in deltas for call in d.tool_calls]
    assert calls[0].name == "git_status"
    assert calls[0].arguments == {"repo": "."}


@pytest.mark.asyncio
async def test_gemini_stream_parses_text_and_function_call() -> None:
    events = [
        {
            "candidates": [
                {"content": {"parts": [{"text": "Hi "}]}, "finishReason": None}
            ]
        },
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "there"},
                            {"functionCall": {"name": "fs_list", "args": {"path": "."}}},
                        ]
                    },
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 4},
        },
    ]
    body = "".join(f"data: {json.dumps(event)}\n\n" for event in events).encode()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "gem-key"
        return httpx.Response(200, content=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GeminiProvider(
            ProviderSettings(id="gemini", kind="gemini", models=["gemini-test"]),
            api_key="gem-key",
            http_client=client,
        )
        deltas = [
            delta
            async for delta in provider.stream_chat(
                ChatRequest(model="gemini-test", messages=[ChatMessage(role="user", content="hi")])
            )
        ]
    assert "".join(d.text for d in deltas) == "Hi there"
    calls = [call for d in deltas for call in d.tool_calls]
    assert calls and calls[0].name == "fs_list"


class FailingProvider:
    id = "broken"

    async def stream_chat(self, request):
        raise ProviderError("nope", provider="broken")
        yield Delta()  # pragma: no cover

    async def health(self):
        from nova.providers.base import HealthStatus

        return HealthStatus(ok=False, provider="broken", message="down")

    async def close(self):
        return None


class WorkingProvider:
    id = "working"

    def __init__(self) -> None:
        self.calls = 0

    async def stream_chat(self, request):
        self.calls += 1
        yield Delta(text="fallback answer")

    async def health(self):
        from nova.providers.base import HealthStatus

        return HealthStatus(ok=True, provider="working")

    async def close(self):
        return None


@pytest.mark.asyncio
async def test_registry_falls_back_to_second_provider() -> None:
    from nova.core.config import Settings
    from nova.providers.registry import ProviderState

    settings = Settings(default_model="broken/model")
    registry = ProviderRegistry(settings)
    registry.states = {
        "broken": ProviderState(
            config=ProviderSettings(id="broken", kind="openai", models=["model"]),
            provider=FailingProvider(),
        ),
        "working": ProviderState(
            config=ProviderSettings(id="working", kind="openai", models=["model2"]),
            provider=WorkingProvider(),
        ),
    }
    text = ""
    async for delta in registry.stream(
        "broken/model", {"messages": [ChatMessage(role="user", content="hi")]}
    ):
        text += delta.text
    assert text == "fallback answer"


@pytest.mark.asyncio
async def test_registry_health_and_status() -> None:
    from nova.core.config import Settings
    from nova.providers.registry import ProviderState

    settings = Settings(default_model="working/model2")
    registry = ProviderRegistry(settings)
    registry.states = {
        "working": ProviderState(
            config=ProviderSettings(id="working", kind="openai", models=["model2"], enabled=True),
            provider=WorkingProvider(),
        )
    }
    health = await registry.health()
    assert health[0].ok is True
    assert registry.status()[0]["id"] == "working"


def test_registry_unknown_model_raises() -> None:
    from nova.core.config import Settings

    settings = Settings(default_model="nope/model", providers=[])
    settings.config_file = __import__("pathlib").Path("/nonexistent.json")
    registry = ProviderRegistry(settings)
    with pytest.raises(NoProviderError):
        registry.resolve(None)
