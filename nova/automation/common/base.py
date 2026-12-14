"""Desktop automation seam.

Agents call AutomationService, never OS APIs. A backend reports honestly what
it can do; unsupported actions raise UnsupportedCapability instead of silently
doing nothing. Every action returns only after checking the result when the
platform allows it.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nova.core.errors import UnsupportedCapability


@dataclass(slots=True)
class WindowInfo:
    id: str
    title: str
    app: str = ""
    pid: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "title": self.title, "app": self.app, "pid": self.pid}


@dataclass(slots=True)
class CapabilitySet:
    launch_app: bool = False
    list_windows: bool = False
    focus_window: bool = False
    type_text: bool = False
    press_keys: bool = False
    click: bool = False
    screenshot: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "launch_app": self.launch_app,
            "list_windows": self.list_windows,
            "focus_window": self.focus_window,
            "type_text": self.type_text,
            "press_keys": self.press_keys,
            "click": self.click,
            "screenshot": self.screenshot,
            "notes": self.notes,
        }


class DesktopBackend(abc.ABC):
    name = "base"
    display_server = "unknown"

    @abc.abstractmethod
    def capabilities(self) -> CapabilitySet:
        """Report what this backend can really do on this machine."""

    def missing(self, feature: str) -> UnsupportedCapability:
        return UnsupportedCapability(
            f"'{feature}' is not available with the {self.name} backend "
            f"({self.display_server}). {self._hint()}"
        )

    def _hint(self) -> str:
        return "See docs/LIMITATIONS.md for platform requirements."

    # ---- actions ---------------------------------------------------------
    async def launch_app(self, target: str, args: list[str] | None = None) -> int | None:
        raise self.missing("launch_app")

    async def list_windows(self) -> list[WindowInfo]:
        raise self.missing("list_windows")

    async def focus_window(self, target: str) -> bool:
        raise self.missing("focus_window")

    async def type_text(self, text: str) -> None:
        raise self.missing("type_text")

    async def press_keys(self, keys: str) -> None:
        raise self.missing("press_keys")

    async def click(self, x: int, y: int, button: str = "left") -> None:
        raise self.missing("click")

    async def screenshot(self, destination: Path | None = None) -> Path:
        raise self.missing("screenshot")
