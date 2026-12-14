"""Provider registry: construction, model resolution, fallback and usage tracking."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from nova.core.config import ProviderSettings, Settings
from nova.core.errors import NoProviderError, NotFoundError, ProviderError
from nova.providers.anthropic import AnthropicProvider
from nova.providers.base import ChatRequest, Delta, HealthStatus, Provider, ToolSpec, Usage
from nova.providers.gemini import GeminiProvider
from nova.providers.http import resolve_api_key
from nova.providers.openai_compatible import (
    OllamaProvider,
    OpenAICompatibleProvider,
    OpenAIProvider,
    OpenRouterProvider,
)

ADAPTERS: dict[str, type[Provider]] = {
    "openai": OpenAIProvider,
    "openrouter": OpenRouterProvider,
    "ollama": OllamaProvider,
    "openai_compatible": OpenAICompatibleProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
}


@dataclass
class ProviderState:
    config: ProviderSettings
    provider: Provider | None = None
    error: str | None = None
    requests: int = 0
    failures: int = 0
    usage: Usage = field(default_factory=Usage)


class ProviderRegistry:
    """Instagram-free seam: callers ask for a model reference, not an adapter."""

    def __init__(self, settings: Settings, *, http_client: Any = None) -> None:
        self.settings = settings
        self._http_client = http_client
        self.states: dict[str, ProviderState] = {}
        for config in settings.provider_configs():
            self.states[config.id] = ProviderState(config=config)

    # ---- construction ----------------------------------------------------
    def _get(self, provider_id: str) -> Provider:
        state = self.states.get(provider_id)
        if state is None:
            raise NotFoundError(f"Unknown provider '{provider_id}'")
        if state.provider is not None:
            return state.provider
        adapter = ADAPTERS.get(state.config.kind)
        if adapter is None:
            raise NotFoundError(f"Provider kind '{state.config.kind}' is not supported")
        state.provider = adapter(
            state.config,
            resolve_api_key(state.config.api_key_env),
            http_client=self._http_client,
        )
        return state.provider

    def enabled_providers(self) -> list[ProviderState]:
        return [s for s in self.states.values() if s.config.enabled]

    def resolve(self, model_ref: str | None) -> tuple[str, str]:
        """Return (provider_id, model). Raises NoProviderError when nothing fits."""
        ref = model_ref or self.settings.default_model
        if "/" in ref:
            provider_id, model = ref.split("/", 1)
            if provider_id in self.states and model:
                return provider_id, model
        for state in self.enabled_providers():
            if ref in state.config.models:
                return state.config.id, ref
        if "/" in ref:
            provider_id, model = ref.split("/", 1)
            if provider_id in self.states:
                return provider_id, model
        raise NoProviderError(
            f"No enabled provider serves model '{ref}'. "
            "Add a provider and API key in Settings → AI providers."
        )

    def candidates(self, model_ref: str | None) -> list[tuple[str, str]]:
        """Primary model first, then every enabled provider's first model as fallback."""
        primary = self.resolve(model_ref)
        ordered = [primary]
        for state in self.enabled_providers():
            if state.config.id == primary[0] or not state.config.models:
                continue
            ordered.append((state.config.id, state.config.models[0]))
        return ordered

    # ---- inference -------------------------------------------------------
    async def stream(
        self,
        model_ref: str | None,
        request_kwargs: dict[str, Any],
        tools: list[ToolSpec] | None = None,
    ) -> AsyncIterator[Delta]:
        candidates = self.candidates(model_ref)
        last_error: Exception | None = None
        for provider_id, model in candidates:
            emitted = False
            try:
                provider = self._get(provider_id)
                state = self.states[provider_id]
                state.requests += 1
                request = ChatRequest(model=model, tools=tools or [], **request_kwargs)
                async for delta in provider.stream_chat(request):
                    emitted = emitted or bool(delta.text or delta.tool_calls)
                    if delta.usage:
                        state.usage.add(delta.usage)
                    yield delta
                return
            except ProviderError as exc:
                last_error = exc
                state = self.states.get(provider_id)
                if state is not None:
                    state.failures += 1
                if emitted or not exc.retryable:
                    raise
                # fall through to the next provider
            except Exception as exc:  # noqa: BLE001 - adapters normalize network errors
                last_error = ProviderError(f"{provider_id}: {exc}", provider=provider_id)
                if emitted:
                    raise last_error from exc
        if last_error:
            raise last_error
        raise NoProviderError("No AI provider is configured. Add one in Settings → AI providers.")

    async def health(self) -> list[HealthStatus]:
        results: list[HealthStatus] = []
        for state in self.states.values():
            if not state.config.enabled:
                continue
            try:
                provider = self._get(state.config.id)
                results.append(await provider.health())
            except Exception as exc:  # noqa: BLE001 - health must never raise
                results.append(
                    HealthStatus(ok=False, provider=state.config.id, message=str(exc))
                )
        return results

    def status(self) -> list[dict[str, Any]]:
        out = []
        for state in self.states.values():
            key_env = state.config.api_key_env
            out.append(
                {
                    "id": state.config.id,
                    "kind": state.config.kind,
                    "enabled": state.config.enabled,
                    "models": state.config.models,
                    "has_key": bool(resolve_api_key(key_env)) if key_env else state.config.kind == "ollama",
                    "key_env": key_env,
                    "requests": state.requests,
                    "failures": state.failures,
                    "tokens": state.usage.total,
                    "error": state.error,
                }
            )
        return out

    async def close(self) -> None:
        for state in self.states.values():
            if state.provider is not None:
                await state.provider.close()
