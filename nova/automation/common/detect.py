"""Platform detection for automation backends."""

from __future__ import annotations

import os
import platform
import shutil


def display_server() -> str:
    if platform.system() == "Windows":
        return "windows"
    if platform.system() == "Darwin":
        return "macos"
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "headless"


def has_command(name: str) -> bool:
    return shutil.which(name) is not None


def build_backend() -> object:
    from nova.automation.common.base import DesktopBackend
    from nova.automation.linux.adapter import LinuxBackend
    from nova.automation.windows.adapter import WindowsBackend

    system = platform.system()
    backend: DesktopBackend
    if system == "Windows":
        backend = WindowsBackend()
    elif system == "Linux":
        backend = LinuxBackend()
    else:
        backend = _NullBackend(system)
    return backend


class _NullBackend:
    """Explicit no-op backend for platforms we do not support yet."""

    def __init__(self, system: str) -> None:
        self.system = system
        self.name = f"unsupported:{system.lower()}"
        self.display_server = display_server()

    def capabilities(self):
        from nova.automation.common.base import CapabilitySet

        return CapabilitySet(notes=[f"Desktop automation is not implemented for {self.system}."])

    def _missing(self, feature: str):
        from nova.core.errors import UnsupportedCapability

        return UnsupportedCapability(
            f"Desktop automation ({feature}) is not supported on {self.system}. "
            "Windows and Linux are the supported platforms."
        )

    async def launch_app(self, target, args=None):
        raise self._missing("launch_app")

    async def list_windows(self):
        raise self._missing("list_windows")

    async def focus_window(self, target):
        raise self._missing("focus_window")

    async def type_text(self, text):
        raise self._missing("type_text")

    async def press_keys(self, keys):
        raise self._missing("press_keys")

    async def click(self, x, y, button="left"):
        raise self._missing("click")

    async def screenshot(self, destination=None):
        raise self._missing("screenshot")
