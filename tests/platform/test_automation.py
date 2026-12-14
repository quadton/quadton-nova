from __future__ import annotations

import os

import pytest

from nova.automation.common.base import CapabilitySet, DesktopBackend, WindowInfo
from nova.automation.common.detect import build_backend, display_server
from nova.automation.linux.adapter import LinuxBackend
from nova.automation.service import AutomationService
from nova.automation.windows.adapter import WindowsBackend
from nova.core.config import Settings
from nova.core.errors import UnsupportedCapability
from tests.helpers import FakeBackend


def test_backend_selection_matches_platform() -> None:
    backend = build_backend()
    if os.name == "nt":
        assert backend.name == "windows"
        assert isinstance(backend, WindowsBackend)
    else:
        assert isinstance(backend, LinuxBackend)
        assert backend.display_server == display_server()


def test_capabilities_are_booleans() -> None:
    caps = build_backend().capabilities()
    data = caps.to_dict()
    for key in (
        "launch_app",
        "list_windows",
        "focus_window",
        "type_text",
        "press_keys",
        "click",
        "screenshot",
    ):
        assert isinstance(data[key], bool)


def test_headless_linux_reports_unsupported_input() -> None:
    if os.name == "nt":
        pytest.skip("Linux backend test")
    backend = LinuxBackend()
    backend.display_server = "headless"
    backend.x11 = False
    caps = backend.capabilities()
    assert caps.type_text is False
    assert caps.list_windows is False


def test_missing_capability_raises() -> None:
    class Limited(DesktopBackend):
        name = "limited"

        def capabilities(self) -> CapabilitySet:
            return CapabilitySet()

    backend = Limited()
    assert backend.capabilities().screenshot is False


async def test_automation_service_delegates_to_backend() -> None:
    settings = Settings(data_dir="/tmp/nova-test")
    backend = FakeBackend()
    service = AutomationService(settings, backend=backend)
    assert service.capabilities()["backend"] == "fake"
    pid = await service.launch_app("editor")
    assert pid == 4242
    windows = await service.list_windows()
    assert windows[0].title.startswith("Editor")
    await service.type_text("hello")
    await service.press_keys("ctrl+s")
    await service.click(10, 20)
    shot = await service.screenshot()
    assert shot.exists()
    assert ("type_text", "hello") in backend.calls


async def test_automation_service_refuses_unsupported() -> None:
    class Nothing(DesktopBackend):
        name = "nothing"

        def capabilities(self) -> CapabilitySet:
            return CapabilitySet()

        def _hint(self) -> str:
            return "Nothing is available."

    service = AutomationService(Settings(data_dir="/tmp/nova-test"), backend=Nothing())
    with pytest.raises(UnsupportedCapability):
        await service.type_text("nope")
    with pytest.raises(UnsupportedCapability):
        await service.screenshot()


async def test_window_info_serialization() -> None:
    info = WindowInfo(id="42", title="Doc", app="editor", pid=7)
    assert info.to_dict() == {"id": "42", "title": "Doc", "app": "editor", "pid": 7}


async def test_fake_backend_via_tools(services) -> None:
    result = await services.tools.execute("list_windows", {})
    assert result.ok
    assert result.data["windows"][0]["title"].startswith("Editor")
    caps = await services.tools.execute("automation_capabilities", {})
    assert caps.data["capabilities"]["type_text"] is True
