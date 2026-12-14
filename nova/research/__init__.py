"""Web research package."""

from nova.research.extract import extract_html
from nova.research.search import (
    DuckDuckGoProvider,
    SearchProvider,
    SearchResult,
    TavilyProvider,
)
from nova.research.service import ResearchService

__all__ = [
    "DuckDuckGoProvider",
    "ResearchService",
    "SearchProvider",
    "SearchResult",
    "TavilyProvider",
    "extract_html",
]
