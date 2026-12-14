"""HTML → readable text extraction with title, links and metadata."""

from __future__ import annotations

from html.parser import HTMLParser
from typing import Any


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self._skip_depth = 0
        self._chunks: list[str] = []
        self.links: list[dict[str, str]] = []
        self._current_link: dict[str, str] | None = None
        self.description = ""
        self._capture_meta = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {k.lower(): (v or "") for k, v in attrs}
        if tag in ("script", "style", "noscript", "svg", "iframe"):
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "a":
            href = attributes.get("href", "")
            self._current_link = {"href": href}
        elif tag == "meta" and attributes.get("name", "").lower() == "description":
            self.description = attributes.get("content", "")
        elif tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "section"):
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript", "svg", "iframe"):
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag == "title":
            self._in_title = False
        elif tag == "a" and self._current_link is not None:
            if self._current_link.get("text") and self._current_link.get("href", "").startswith("http"):
                self.links.append(self._current_link)
            self._current_link = None

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        text = data.strip()
        if not text:
            return
        if self._in_title:
            self.title += text
            return
        self._chunks.append(text + " ")
        if self._current_link is not None:
            self._current_link["text"] = (self._current_link.get("text", "") + " " + text).strip()[:200]

    def text(self) -> str:
        joined = "".join(self._chunks)
        lines = [line.strip() for line in joined.splitlines()]
        clean: list[str] = []
        for line in lines:
            if not line:
                continue
            if clean and clean[-1] == line:
                continue
            clean.append(line)
        return "\n".join(clean)


def extract_html(page: str) -> dict[str, Any]:
    parser = _Extractor()
    try:
        parser.feed(page)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed HTML must not crash research
        pass
    return {
        "title": parser.title.strip() or "(untitled page)",
        "description": parser.description,
        "text": parser.text(),
        "links": parser.links[:80],
    }
