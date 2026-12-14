"""Linux desktop automation.

X11: wmctrl + xdotool + scrot/import.
Wayland: only what the compositor exposes (usually grim for screenshots and
wl-copy for clipboard); window control and synthetic input are reported as
unsupported unless xdotool works through XWayland.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

from nova.automation.common.base import CapabilitySet, DesktopBackend, WindowInfo
from nova.automation.common.detect import display_server, has_command
from nova.core.errors import ToolError


async def _run(*args: str, timeout: float = 10.0) -> tuple[int, str]:
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError:
        process.kill()
        raise ToolError(f"Command timed out: {' '.join(args)}") from None
    return process.returncode or 0, stdout.decode("utf-8", "replace")


class LinuxBackend(DesktopBackend):
    name = "linux"

    def __init__(self) -> None:
        self.display_server = display_server()
        self.has_wmctrl = has_command("wmctrl")
        self.has_xdotool = has_command("xdotool")
        self.has_grim = has_command("grim")
        self.has_scrot = has_command("scrot")
        self.has_import = has_command("import")
        self.has_xdg_open = has_command("xdg-open")
        self.x11 = self.display_server == "x11"

    def capabilities(self) -> CapabilitySet:
        notes: list[str] = []
        if self.display_server == "wayland":
            notes.append(
                "Wayland session: synthetic input and window control are limited by the compositor."
            )
        if self.display_server == "headless":
            notes.append("No graphical session detected (DISPLAY/WAYLAND_DISPLAY unset).")
        if not (self.has_grim or self.has_scrot or self.has_import):
            notes.append("Install grim (Wayland) or scrot/import (X11) to enable screenshots.")
        if self.x11 and not self.has_xdotool:
            notes.append("Install xdotool to enable typing, key presses and clicks.")
        if self.x11 and not self.has_wmctrl:
            notes.append("Install wmctrl to enable window listing and focus.")
        return CapabilitySet(
            launch_app=True,
            list_windows=self.x11 and self.has_wmctrl,
            focus_window=self.x11 and self.has_wmctrl,
            type_text=self.x11 and self.has_xdotool,
            press_keys=self.x11 and self.has_xdotool,
            click=self.x11 and self.has_xdotool,
            screenshot=self.has_grim or self.has_scrot or self.has_import,
            notes=notes,
        )

    def _hint(self) -> str:
        return "Install wmctrl, xdotool and scrot (X11) or grim (Wayland)."

    async def launch_app(self, target: str, args: list[str] | None = None) -> int | None:
        args = args or []
        path = Path(target).expanduser()
        if path.exists():
            program: list[str] = [str(path)]
        elif self.has_xdg_open and (target.startswith(("http://", "https://", "mailto:"))):
            program = ["xdg-open", target]
        else:
            executable = shutil.which(target)
            if not executable:
                raise ToolError(f"Application '{target}' was not found on PATH")
            program = [executable]
        process = await asyncio.create_subprocess_exec(
            *program,
            *args,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
        return process.pid

    async def list_windows(self) -> list[WindowInfo]:
        if not self.capabilities().list_windows:
            raise self.missing("list_windows")
        code, output = await _run("wmctrl", "-lp")
        if code != 0:
            raise ToolError(f"wmctrl failed: {output.strip()}")
        windows: list[WindowInfo] = []
        for line in output.splitlines():
            fields = line.split(None, 4)
            if len(fields) < 5:
                continue
            window_id, _desktop, pid, _host, title = fields
            app = _process_name(int(pid)) if pid.isdigit() else ""
            windows.append(WindowInfo(id=window_id, title=title.strip(), app=app, pid=int(pid) if pid.isdigit() else None))
        return windows

    async def focus_window(self, target: str) -> bool:
        if not self.capabilities().focus_window:
            raise self.missing("focus_window")
        for window in await self.list_windows():
            if target == window.id or target.lower() in window.title.lower():
                code, _ = await _run("wmctrl", "-ia", window.id)
                if code != 0:
                    return False
                await asyncio.sleep(0.2)
                active = await self._active_window()
                return active is None or target.lower() in active.lower() or active == window.id
        return False

    async def _active_window(self) -> str | None:
        code, output = await _run("xdotool", "getactivewindow", "getwindowname")
        return output.strip() if code == 0 else None

    async def type_text(self, text: str) -> None:
        if not self.capabilities().type_text:
            raise self.missing("type_text")
        code, output = await _run("xdotool", "type", "--delay", "12", "--", text, timeout=60)
        if code != 0:
            raise ToolError(f"xdotool type failed: {output.strip()}")

    async def press_keys(self, keys: str) -> None:
        if not self.capabilities().press_keys:
            raise self.missing("press_keys")
        combo = "+".join(part.strip() for part in keys.replace("-", "+").split("+") if part.strip())
        code, output = await _run("xdotool", "key", "--clearmodifiers", combo)
        if code != 0:
            raise ToolError(f"xdotool key failed: {output.strip()}")

    async def click(self, x: int, y: int, button: str = "left") -> None:
        if not self.capabilities().click:
            raise self.missing("click")
        number = {"left": "1", "middle": "2", "right": "3"}.get(button, "1")
        if await _run("xdotool", "mousemove", "--sync", str(x), str(y))[0] != 0:
            raise ToolError("Could not move the pointer")
        code, output = await _run("xdotool", "click", number)
        if code != 0:
            raise ToolError(f"xdotool click failed: {output.strip()}")

    async def screenshot(self, destination: Path | None = None) -> Path:
        if not self.capabilities().screenshot:
            raise self.missing("screenshot")
        target = destination or Path(
            os.environ.get("NOVA_SHOT_DIR", "/tmp")
        ) / f"nova-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        if self.has_grim and self.display_server == "wayland":
            code, output = await _run("grim", str(target))
        elif self.has_scrot:
            code, output = await _run("scrot", "-o", str(target))
        else:
            code, output = await _run("import", "-window", "root", str(target))
        if code != 0 or not target.exists():
            raise ToolError(f"Screenshot failed: {output.strip()}")
        return target


def _process_name(pid: int) -> str:
    try:
        import psutil

        return psutil.Process(pid).name()
    except Exception:  # noqa: BLE001 - name lookup is cosmetic
        return ""
