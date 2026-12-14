"""System monitoring with plain-language explanations."""

from __future__ import annotations

import platform
import time
from datetime import UTC, datetime
from typing import Any

import psutil


class SystemMonitor:
    def __init__(self) -> None:
        self.started = time.time()
        psutil.cpu_percent(interval=None)  # prime the counter

    def snapshot(self) -> dict[str, Any]:
        cpu = psutil.cpu_percent(interval=0.15)
        per_core = psutil.cpu_percent(interval=None, percpu=True)
        memory = psutil.virtual_memory()
        try:
            disk = psutil.disk_usage("C:\\" if platform.system() == "Windows" else "/")
        except OSError:
            disk = None
        net = psutil.net_io_counters()
        battery = None
        try:
            battery_info = psutil.sensors_battery()
            if battery_info:
                battery = {
                    "percent": round(battery_info.percent, 1),
                    "plugged": battery_info.power_plugged,
                }
        except (AttributeError, NotImplementedError):
            battery = None
        data = {
            "platform": {
                "system": platform.system(),
                "release": platform.release(),
                "machine": platform.machine(),
                "python": platform.python_version(),
            },
            "cpu": {"percent": round(cpu, 1), "cores": psutil.cpu_count(logical=True), "per_core": per_core},
            "memory": {
                "percent": round(memory.percent, 1),
                "used_mb": round(memory.used / 1024 / 1024, 1),
                "total_mb": round(memory.total / 1024 / 1024, 1),
            },
            "disk": (
                {
                    "percent": round(disk.percent, 1),
                    "used_gb": round(disk.used / 1024**3, 1),
                    "total_gb": round(disk.total / 1024**3, 1),
                }
                if disk
                else None
            ),
            "network": {
                "sent_mb": round(net.bytes_sent / 1024 / 1024, 1),
                "received_mb": round(net.bytes_recv / 1024 / 1024, 1),
            },
            "uptime_seconds": int(time.time() - psutil.boot_time()),
            "battery": battery,
            "timestamp": datetime.now(UTC).isoformat(),
        }
        data["summary"] = self.explain(data)
        data["health"] = self.health(data)
        return data

    def processes(self, *, limit: int = 15, sort: str = "cpu") -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info", "username"]):
            try:
                info = proc.info
                memory = info.get("memory_info")
                rows.append(
                    {
                        "pid": info["pid"],
                        "name": info.get("name") or "?",
                        "cpu": round(info.get("cpu_percent") or 0.0, 1),
                        "memory_mb": round((memory.rss if memory else 0) / 1024 / 1024, 1),
                        "user": info.get("username") or "",
                    }
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        key = "memory_mb" if sort == "memory" else "cpu"
        rows.sort(key=lambda r: r[key], reverse=True)
        return rows[:limit]

    @staticmethod
    def health(data: dict[str, Any]) -> str:
        cpu = data["cpu"]["percent"]
        memory = data["memory"]["percent"]
        disk = (data["disk"] or {}).get("percent", 0)
        if cpu > 90 or memory > 92 or disk > 95:
            return "critical"
        if cpu > 70 or memory > 80 or disk > 88:
            return "warning"
        return "ok"

    @staticmethod
    def explain(data: dict[str, Any]) -> str:
        cpu = data["cpu"]["percent"]
        memory = data["memory"]["percent"]
        disk = data["disk"]["percent"] if data.get("disk") else None
        parts = [f"CPU is at {cpu:.0f}% across {data['cpu']['cores']} logical cores."]
        if cpu > 85:
            parts.append("CPU load is very high; a process is probably busy or stuck.")
        elif cpu > 60:
            parts.append("CPU load is elevated but not critical.")
        parts.append(
            f"Memory uses {memory:.0f}% ({data['memory']['used_mb']:.0f} of "
            f"{data['memory']['total_mb']:.0f} MB)."
        )
        if memory > 88:
            parts.append("Memory is nearly full; closing unused applications will help.")
        if disk is not None:
            parts.append(f"Disk is {disk:.0f}% full.")
            if disk > 90:
                parts.append("Free disk space soon to avoid slow writes and failed updates.")
        return " ".join(parts)
