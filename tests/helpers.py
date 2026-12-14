"""Test doubles shared by the suite."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nova.automation.common.base import CapabilitySet, DesktopBackend, WindowInfo
from nova.core.config import ProviderSettings
from nova.core.services import Services
from nova.providers.base import ChatRequest, Delta, HealthStatus, Provider
from nova.providers.registry import ProviderState


class ScriptedProvider(Provider):
    """Replays a script: one list of Deltas per model call."""

    kind = "fake"

    def __init__(self, script: list[list[Delta]] | None = None, *, fail: bool = False) -> None:
        self.config = ProviderSettings(id="fake", kind="openai_compatible", models=["model"])
        self.id = "fake"
        self.script = list(script or [])
        self.fail = fail
        self.requests: list[ChatRequest] = []

    @property
    def needs_key(self) -> bool:
        return False

    @property
    def models(self) -> list[str]:
        return ["model"]

    async def stream_chat(self, request: ChatRequest):
        self.requests.append(request)
        if self.fail:
            from nova.core.errors import ProviderError

            raise ProviderError("fake provider failure", provider="fake")
        deltas = self.script.pop(0) if self.script else [Delta(text="Done.")]
        for delta in deltas:
            yield delta

    async def health(self) -> HealthStatus:
        return HealthStatus(ok=True, provider="fake", message="scripted")


class FakeBackend(DesktopBackend):
    name = "fake"
    display_server = "virtual"

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.windows = [WindowInfo(id="1", title="Editor - notes.txt", app="editor", pid=42)]

    def capabilities(self) -> CapabilitySet:
        return CapabilitySet(
            launch_app=True,
            list_windows=True,
            focus_window=True,
            type_text=True,
            press_keys=True,
            click=True,
            screenshot=True,
        )

    async def launch_app(self, target: str, args: list[str] | None = None) -> int | None:
        self.calls.append(("launch_app", target))
        return 4242

    async def list_windows(self) -> list[WindowInfo]:
        return self.windows

    async def focus_window(self, target: str) -> bool:
        self.calls.append(("focus_window", target))
        return True

    async def type_text(self, text: str) -> None:
        self.calls.append(("type_text", text))

    async def press_keys(self, keys: str) -> None:
        self.calls.append(("press_keys", keys))

    async def click(self, x: int, y: int, button: str = "left") -> None:
        self.calls.append(("click", (x, y, button)))

    async def screenshot(self, destination: Path | None = None) -> Path:
        target = Path(destination or "/tmp") / "shot.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x89PNG\r\n\x1a\nfake")
        return target


def plan_delta(steps: list[dict[str, str]]) -> Delta:
    """A planner response understood by Planner._parse_plan."""
    import json

    return Delta(text=json.dumps(steps))


def install_fake_provider(
    services: Services, script: list[list[Delta]] | None = None, *, fail: bool = False
) -> ScriptedProvider:
    provider = ScriptedProvider(script, fail=fail)
    services.providers.states = {
        "fake": ProviderState(
            config=ProviderSettings(id="fake", kind="openai_compatible", models=["model"]),
            provider=provider,
        )
    }
    services.settings.default_model = "fake/model"
    return provider
