"""Small HTTP helpers shared by provider adapters."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from nova.core.errors import ProviderError


def resolve_api_key(env_name: str | None) -> str | None:
    import os

    if not env_name:
        return None
    value = os.environ.get(env_name)
    return value.strip() if value and value.strip() else None


async def iter_sse(response: httpx.Response) -> AsyncIterator[str]:
    """Yield `data:` payload strings from a Server-Sent Events response."""
    buffer = ""
    async for chunk in response.aiter_text():
        buffer += chunk
        while "\n" in buffer:
            raw, buffer = buffer.split("\n", 1)
            line = raw.strip()
            if not line:
                continue
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    yield payload


async def post_json(
    client: httpx.AsyncClient, url: str, headers: dict[str, str], payload: dict[str, Any]
) -> dict[str, Any]:
    try:
        response = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise ProviderError(f"Network error calling {url}: {exc}") from exc
    if response.status_code >= 400:
        raise ProviderError(
            f"HTTP {response.status_code} from {url}: {response.text[:400]}",
            retryable=response.status_code >= 500 or response.status_code == 429,
        )
    try:
        return response.json()
    except json.JSONDecodeError as exc:
        raise ProviderError(f"Invalid JSON from {url}") from exc


def parse_tool_arguments(raw: str) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        raise ProviderError(f"Model produced invalid tool arguments: {raw[:200]}") from None
    return parsed if isinstance(parsed, dict) else {"value": parsed}
