"""Research service: search across providers, fetch pages, build cited reports."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from nova.core.config import Settings
from nova.core.errors import ToolError
from nova.research.extract import extract_html
from nova.research.search import SearchError, SearchProvider, build_search_providers, user_agent


class ResearchService:
    def __init__(self, settings: Settings, *, providers: list[SearchProvider] | None = None) -> None:
        self.settings = settings
        self.providers = providers if providers is not None else build_search_providers()
        self._client: httpx.AsyncClient | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                follow_redirects=True,
                headers={"User-Agent": user_agent()},
            )
        return self._client

    async def search(self, query: str, *, limit: int = 6) -> list[dict[str, str]]:
        if not query.strip():
            raise ToolError("Search query is empty")
        errors: list[str] = []
        for provider in self.providers:
            try:
                results = await provider.search(query, limit, self.client)
                if results:
                    return [r.to_dict() for r in results]
            except SearchError as exc:
                errors.append(f"{provider.name}: {exc}")
            except Exception as exc:  # noqa: BLE001 - a broken provider must not stop research
                errors.append(f"{provider.name}: {type(exc).__name__}: {exc}")
        if errors:
            raise ToolError("All search providers failed — " + "; ".join(errors))
        return []

    async def fetch_page(self, url: str, *, max_chars: int = 12_000) -> dict[str, Any]:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ToolError("Only http(s) URLs can be fetched")
        if _is_private_host(parsed.hostname or ""):
            raise ToolError("Refusing to fetch a private or loopback address")
        try:
            response = await self.client.get(url)
        except httpx.HTTPError as exc:
            raise ToolError(f"Could not fetch {url}: {exc}") from exc
        if response.status_code >= 400:
            raise ToolError(f"{url} returned HTTP {response.status_code}")
        content_type = response.headers.get("content-type", "")
        if "pdf" in content_type:
            return {
                "url": url,
                "title": url.rsplit("/", 1)[-1] or url,
                "text": "(PDF detected. Text extraction from PDFs needs an optional dependency.)",
                "links": [],
            }
        if "html" not in content_type and "text" not in content_type:
            raise ToolError(f"Unsupported content type: {content_type or 'unknown'}")
        extracted = extract_html(response.text)
        return {
            "url": str(response.url),
            "title": extracted["title"],
            "text": extracted["text"][:max_chars],
            "links": extracted["links"],
            "description": extracted["description"],
        }

    async def research(self, query: str, *, limit: int = 5, fetch_top: int = 2) -> dict[str, Any]:
        results = await self.search(query, limit=limit)
        sources: list[dict[str, Any]] = []
        for result in results[:fetch_top]:
            try:
                page = await self.fetch_page(result["url"], max_chars=6000)
                sources.append({**result, "text": page["text"]})
            except ToolError as exc:
                sources.append({**result, "error": str(exc)})
        for result in results[fetch_top:]:
            sources.append({**result})
        return {"query": query, "sources": sources, "report": self.build_report(query, sources)}

    @staticmethod
    def build_report(query: str, sources: list[dict[str, Any]]) -> str:
        if not sources:
            return f"No sources were found for: {query}"
        lines = [f"# Research: {query}", ""]
        for index, source in enumerate(sources, start=1):
            lines.append(f"[{index}] {source.get('title', 'Untitled')}")
            lines.append(f"    {source.get('url', '')}")
            snippet = (source.get("text") or source.get("snippet") or "").strip()
            if snippet:
                lines.append(f"    {snippet[:600]}")
            if source.get("error"):
                lines.append(f"    (could not read page: {source['error']})")
            lines.append("")
        lines.append("Sources are listed above. Verify each claim against its source before use.")
        return "\n".join(lines)

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()


def _is_private_host(host: str) -> bool:
    import ipaddress
    import socket

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        try:
            address = ipaddress.ip_address(socket.gethostbyname(host))
        except (OSError, ValueError):
            return False
    return address.is_private or address.is_loopback or address.is_link_local
