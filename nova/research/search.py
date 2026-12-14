"""Search-provider seam.

Two real adapters ship: DuckDuckGo HTML (no key) and Tavily (key). A provider
failure raises SearchError; ResearchService moves to the next provider.
"""

from __future__ import annotations

import abc
import html
import os
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx


class SearchError(Exception):
    pass


@dataclass(slots=True)
class SearchResult:
    title: str
    url: str
    snippet: str = ""
    provider: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"title": self.title, "url": self.url, "snippet": self.snippet, "provider": self.provider}


class SearchProvider(abc.ABC):
    name: str

    @abc.abstractmethod
    async def search(self, query: str, limit: int, client: httpx.AsyncClient) -> list[SearchResult]:
        ...


class DuckDuckGoProvider(SearchProvider):
    name = "duckduckgo"

    async def search(self, query: str, limit: int, client: httpx.AsyncClient) -> list[SearchResult]:
        try:
            response = await client.post(
                "https://html.duckduckgo.com/html/",
                data={"q": query},
                headers={"User-Agent": user_agent()},
            )
        except httpx.HTTPError as exc:
            raise SearchError(f"DuckDuckGo request failed: {exc}") from exc
        if response.status_code >= 400:
            raise SearchError(f"DuckDuckGo returned HTTP {response.status_code}")
        return parse_duckduckgo(response.text, limit)


def parse_duckduckgo(page: str, limit: int) -> list[SearchResult]:
    results: list[SearchResult] = []
    pattern = re.compile(
        r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
        r'(?:<a[^>]+class="result__snippet"[^>]*>(.*?)</a>|</div>)',
        re.S,
    )
    for href, title, snippet in pattern.findall(page):
        url = _clean_ddg_url(href)
        if not url.startswith("http"):
            continue
        results.append(
            SearchResult(
                title=_strip_tags(title),
                url=url,
                snippet=_strip_tags(snippet)[:500],
                provider="duckduckgo",
            )
        )
        if len(results) >= limit:
            break
    return results


def _clean_ddg_url(href: str) -> str:
    href = html.unescape(href)
    if href.startswith("//duckduckgo.com/l/"):
        href = "https:" + href
    parsed = urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg")
        if target:
            return unquote(target[0])
    return href


class TavilyProvider(SearchProvider):
    name = "tavily"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    async def search(self, query: str, limit: int, client: httpx.AsyncClient) -> list[SearchResult]:
        try:
            response = await client.post(
                "https://api.tavily.com/search",
                json={"api_key": self.api_key, "query": query, "max_results": limit},
            )
        except httpx.HTTPError as exc:
            raise SearchError(f"Tavily request failed: {exc}") from exc
        if response.status_code >= 400:
            raise SearchError(f"Tavily returned HTTP {response.status_code}")
        data = response.json()
        return [
            SearchResult(
                title=item.get("title", ""),
                url=item.get("url", ""),
                snippet=item.get("content", "")[:500],
                provider="tavily",
            )
            for item in data.get("results", [])
            if item.get("url")
        ]


def build_search_providers() -> list[SearchProvider]:
    providers: list[SearchProvider] = []
    key = os.environ.get("TAVILY_API_KEY")
    if key:
        providers.append(TavilyProvider(key))
    providers.append(DuckDuckGoProvider())
    return providers


def user_agent() -> str:
    return "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def _strip_tags(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def result_dicts(results: list[SearchResult]) -> list[dict[str, Any]]:
    return [r.to_dict() for r in results]
