"""Windows desktop automation through Win32 APIs (ctypes) and PowerShell.

No third-party dependency is required. Actions verify their result where the
API allows it: focus is confirmed with GetForegroundWindow, screenshots are
confirmed to exist and be non-empty.
"""

from __future__ import annotations

import asyncio
import ctypes
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from nova.automation.common.base import CapabilitySet, DesktopBackend, WindowInfo
from nova.automation.common.detect import display_server
from nova.core.errors import ToolError

SW_RESTORE = 9
SW_SHOW = 5


class WindowsBackend(DesktopBackend):
    name = "windows"

    def __init__(self) -> None:
        self.display_server = display_server()
        self._user32 = ctypes.windll.user32 if os.name == "nt" else None

    def capabilities(self) -> CapabilitySet:
        notes: list[str] = []
        if os.name != "nt":
            notes.append("Windows automation is only active on Windows.")
            return CapabilitySet(notes=notes)
        notes.append("Synthetic input is sent with Win32 SendInput/SendKeys.")
        return CapabilitySet(
            launch_app=True,
            list_windows=True,
            focus_window=True,
            type_text=True,
            press_keys=True,
            click=True,
            screenshot=True,
            notes=notes,
        )

    def _hint(self) -> str:
        return "Windows automation requires an interactive desktop session."

    def _require_windows(self) -> None:
        if os.name != "nt" or self._user32 is None:
            raise self.missing("desktop automation")

    async def launch_app(self, target: str, args: list[str] | None = None) -> int | None:
        self._require_windows()
        args = args or []
        path = Path(target).expanduser()
        try:
            if path.exists() and not args:
                os.startfile(str(path))  # type: ignore[attr-defined]  # noqa: S606
                return None
            if path.exists() or path.suffix.lower() in (".exe", ".bat", ".cmd"):
                process = subprocess.Popen(  # noqa: S603
                    [str(path), *args],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
                return process.pid
            process = subprocess.Popen(  # noqa: S603
                ["cmd", "/c", "start", "", target, *args],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            return process.pid
        except OSError as exc:
            raise ToolError(f"Could not launch '{target}': {exc}") from exc

    async def list_windows(self) -> list[WindowInfo]:
        self._require_windows()
        return await asyncio.get_running_loop().run_in_executor(None, self._list_windows_sync)

    def _list_windows_sync(self) -> list[WindowInfo]:
        assert self._user32 is not None
        windows: list[WindowInfo] = []
        enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def callback(hwnd, _lparam):  # type: ignore[no-untyped-def]
            if not self._user32.IsWindowVisible(hwnd):
                return True
            length = self._user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buffer = ctypes.create_unicode_buffer(length + 1)
            self._user32.GetWindowTextW(hwnd, buffer, length + 1)
            pid = ctypes.c_ulong()
            self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            windows.append(
                WindowInfo(
                    id=str(hwnd),
                    title=buffer.value,
                    app=_process_name(pid.value),
                    pid=pid.value or None,
                )
            )
            return True

        self._user32.EnumWindows(enum_proc(callback), 0)
        return windows

    async def focus_window(self, target: str) -> bool:
        self._require_windows()
        for window in await self.list_windows():
            if target == window.id or target.lower() in window.title.lower():
                assert self._user32 is not None
                hwnd = int(window.id)
                self._user32.ShowWindow(hwnd, SW_RESTORE)
                self._user32.SetForegroundWindow(hwnd)
                await asyncio.sleep(0.25)
                return self._user32.GetForegroundWindow() == hwnd
        return False

    async def type_text(self, text: str) -> None:
        self._require_windows()
        escaped = text.replace("{", "{{").replace("}", "}}").replace("+", "{+}")
        await self._send_keys(escaped)

    async def press_keys(self, keys: str) -> None:
        self._require_windows()
        combo = keys.lower().replace("-", "+")
        parts = [p.strip() for p in combo.split("+") if p.strip()]
        mapping = {"ctrl": "^", "control": "^", "alt": "%", "shift": "+", "win": "^({ESC})"}
        modifiers = "".join(mapping.get(p, "") for p in parts[:-1])
        key = parts[-1] if parts else ""
        named = {"tab": "{TAB}", "enter": "{ENTER}", "esc": "{ESC}", "escape": "{ESC}",
                 "space": " ", "backspace": "{BACKSPACE}", "delete": "{DELETE}",
                 "up": "{UP}", "down": "{DOWN}", "left": "{LEFT}", "right": "{RIGHT}",
                 "home": "{HOME}", "end": "{END}", "pageup": "{PGUP}", "pagedown": "{PGDN}"}
        await self._send_keys(f"{modifiers}{named.get(key, key)}")

    async def _send_keys(self, sequence: str) -> None:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            f'[System.Windows.Forms.SendKeys]::SendWait("{sequence}")'
        )
        process = await asyncio.create_subprocess_exec(
            "powershell", "-NoProfile", "-NonInteractive", "-Command", script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=20)
        if process.returncode != 0:
            raise ToolError(f"SendKeys failed: {stdout.decode('utf-8', 'replace')}")

    async def click(self, x: int, y: int, button: str = "left") -> None:
        self._require_windows()
        assert self._user32 is not None
        self._user32.SetCursorPos(int(x), int(y))
        flags = {"left": 0x0002, "right": 0x0008, "middle": 0x0020}.get(button, 0x0002)
        down = {"left": 0x0002, "right": 0x0008, "middle": 0x0020}.get(button, 0x0002)
        up = {"left": 0x0004, "right": 0x0010, "middle": 0x0040}.get(button, 0x0004)
        self._user32.mouse_event(down, 0, 0, 0, 0)
        self._user32.mouse_event(up, 0, 0, 0, 0)
        del flags

    async def screenshot(self, destination: Path | None = None) -> Path:
        self._require_windows()
        target = destination or Path(
            os.environ.get("TEMP", "C:/Windows/Temp")
        ) / f"nova-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        script = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
            "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen; "
            "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height; "
            "$g=[System.Drawing.Graphics]::FromImage($bmp); "
            "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size); "
            f'$bmp.Save("{target}", [System.Drawing.Imaging.ImageFormat]::Png)'
        )
        process = await asyncio.create_subprocess_exec(
            "powershell", "-NoProfile", "-NonInteractive", "-Command", script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=30)
        if process.returncode != 0 or not target.exists() or target.stat().st_size == 0:
            raise ToolError(f"Screenshot failed: {stdout.decode('utf-8', 'replace')[:400]}")
        return target


def _process_name(pid: int) -> str:
    try:
        import psutil

        return psutil.Process(pid).name()
    except Exception:  # noqa: BLE001
        return ""
