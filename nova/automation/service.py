"""AutomationService: the one object agents use for desktop control."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nova.automation.common.base import CapabilitySet, DesktopBackend, WindowInfo
from nova.automation.common.detect import build_backend
from nova.core.config import Settings


class AutomationService:
    def __init__(self, settings: Settings, backend: DesktopBackend | None = None) -> None:
        self.settings = settings
        self.backend: DesktopBackend = backend or build_backend()  # type: ignore[assignment]
        self.shot_dir = settings.data_dir / "screenshots"
        self.shot_dir.mkdir(parents=True, exist_ok=True)

    @property
    def backend_name(self) -> str:
        return getattr(self.backend, "name", "unknown")

    def capabilities(self) -> dict[str, Any]:
        caps: CapabilitySet = self.backend.capabilities()
        data = caps.to_dict()
        data["backend"] = self.backend_name
        data["display_server"] = getattr(self.backend, "display_server", "unknown")
        return data

    def supports(self, feature: str) -> bool:
        caps = self.backend.capabilities()
        return bool(getattr(caps, feature, False))

    async def launch_app(self, target: str, args: list[str] | None = None) -> int | None:
        if not self.supports("launch_app"):
            raise self.backend.missing("launch_app")
        return await self.backend.launch_app(target, args)

    async def list_windows(self) -> list[WindowInfo]:
        if not self.supports("list_windows"):
            raise self.backend.missing("list_windows")
        return await self.backend.list_windows()

    async def focus_window(self, target: str) -> bool:
        if not self.supports("focus_window"):
            raise self.backend.missing("focus_window")
        return await self.backend.focus_window(target)

    async def type_text(self, text: str) -> None:
        if not self.supports("type_text"):
            raise self.backend.missing("type_text")
        await self.backend.type_text(text)

    async def press_keys(self, keys: str) -> None:
        if not self.supports("press_keys"):
            raise self.backend.missing("press_keys")
        await self.backend.press_keys(keys)

    async def click(self, x: int, y: int, button: str = "left") -> None:
        if not self.supports("click"):
            raise self.backend.missing("click")
        await self.backend.click(x, y, button)

    async def screenshot(self, destination: Path | None = None) -> Path:
        if not self.supports("screenshot"):
            raise self.backend.missing("screenshot")
        return await self.backend.screenshot(destination or self.shot_dir)
