"""Central permission system.

Every tool call passes through PermissionPolicy.decide(). Nothing in NOVA may
execute a tool without a decision from here. Modes:

  strict    read/network free; write/execute/destructive/system need approval
  balanced  read/network free; write/execute need approval; destructive/system too
  trusted   read/write/execute/network free; destructive/system still need approval
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Literal

from nova.core.config import Settings
from nova.core.errors import PermissionDenied


class RiskLevel(StrEnum):
    READ = "read"
    NETWORK = "network"
    WRITE = "write"
    EXECUTE = "execute"
    DESTRUCTIVE = "destructive"
    SYSTEM = "system"


Effect = Literal["allow", "approve", "deny"]


@dataclass(slots=True)
class Decision:
    effect: Effect
    reason: str = ""

    @property
    def allowed(self) -> bool:
        return self.effect == "allow"


MODE_MATRIX: dict[str, dict[RiskLevel, Effect]] = {
    "strict": {
        RiskLevel.READ: "allow",
        RiskLevel.NETWORK: "allow",
        RiskLevel.WRITE: "approve",
        RiskLevel.EXECUTE: "approve",
        RiskLevel.DESTRUCTIVE: "approve",
        RiskLevel.SYSTEM: "approve",
    },
    "balanced": {
        RiskLevel.READ: "allow",
        RiskLevel.NETWORK: "allow",
        RiskLevel.WRITE: "approve",
        RiskLevel.EXECUTE: "approve",
        RiskLevel.DESTRUCTIVE: "approve",
        RiskLevel.SYSTEM: "approve",
    },
    "trusted": {
        RiskLevel.READ: "allow",
        RiskLevel.NETWORK: "allow",
        RiskLevel.WRITE: "allow",
        RiskLevel.EXECUTE: "allow",
        RiskLevel.DESTRUCTIVE: "approve",
        RiskLevel.SYSTEM: "approve",
    },
}

# Commands that are never auto-approved and are denied outright.
BLOCKED_COMMAND_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("recursive delete of root or home", re.compile(r"\brm\s+(-[a-zA-Z]*[rf][a-zA-Z]*\s+)+(/|~|\$HOME)(\s|$)")),
    ("disk formatting", re.compile(r"\b(mkfs(\.\w+)?|fdisk|parted|format\s+[a-zA-Z]:)\b", re.I)),
    ("raw disk write", re.compile(r"\bdd\s+[^\n]*\bof=/dev/(sd|nvme|hd)", re.I)),
    ("system power change", re.compile(r"\b(shutdown|reboot|halt|poweroff|init\s+0)\b", re.I)),
    ("windows destructive delete", re.compile(r"\b(del|rd|rmdir)\s+/s\s+/q\s+[a-zA-Z]:\\", re.I)),
    ("fork bomb", re.compile(r":\(\)\s*\{\s*:\|:&\s*\}\s*;:")),
    ("chmod 777 on system paths", re.compile(r"\bchmod\s+(-R\s+)?777\s+/(\s|$)")),
    ("pipe download into shell", re.compile(r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|d)?sh\b", re.I)),
    ("history wipe", re.compile(r"\brm\s+[^\n]*\.(bash|zsh)_history\b")),
    ("credential read", re.compile(r"(\.ssh/id_|\.aws/credentials|\.env\b|Login Data|keychain)", re.I)),
]

SENSITIVE_WRITE_SUFFIXES = (".env", ".pem", ".key", "id_rsa", "id_ed25519")


class PermissionPolicy:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.mode = settings.permission_mode if settings.permission_mode in MODE_MATRIX else "balanced"

    def decide(
        self,
        tool_name: str,
        risk: RiskLevel,
        args: dict | None = None,
        *,
        force_approval: bool = False,
        mode: str | None = None,
    ) -> Decision:
        args = args or {}
        active_mode = mode or self.mode
        matrix = MODE_MATRIX.get(active_mode, MODE_MATRIX["balanced"])

        # Hard denials come first and cannot be overridden by a mode.
        command = str(args.get("command") or "")
        if command:
            denied = self.command_denial(command)
            if denied:
                return Decision("deny", denied)

        for key in ("path", "source", "destination", "directory", "cwd"):
            if args.get(key):
                try:
                    self.guard_path(str(args[key]))
                except PermissionDenied as exc:
                    return Decision("deny", str(exc.message))

        if tool_name.startswith("fs_delete") or risk is RiskLevel.DESTRUCTIVE:
            return Decision("approve", "This action can destroy data. Approval is required.")
        if force_approval:
            return Decision("approve", "This tool always needs your approval.")
        effect = matrix.get(risk, "approve")
        if effect == "approve":
            return Decision("approve", f"Risk level '{risk}' needs approval in '{active_mode}' mode.")
        return Decision(effect)

    # ---- path guard ------------------------------------------------------
    def is_inside_roots(self, path: Path) -> bool:
        resolved = path.expanduser().resolve(strict=False)
        for root in self.settings.root_paths:
            try:
                resolved.relative_to(root)
                return True
            except ValueError:
                continue
        return False

    def guard_path(self, raw: str, *, must_exist: bool = False) -> Path:
        if not raw or "\x00" in raw:
            raise PermissionDenied("Invalid empty path.")
        path = Path(os.path.expandvars(raw)).expanduser()
        resolved = path.resolve(strict=False)
        if not self.is_inside_roots(resolved):
            roots = ", ".join(str(r) for r in self.settings.root_paths)
            raise PermissionDenied(f"Path '{resolved}' is outside the allowed roots ({roots}).")
        if must_exist and not resolved.exists():
            raise PermissionDenied(f"Path '{resolved}' does not exist.")
        return resolved

    # ---- command guard ---------------------------------------------------
    @staticmethod
    def command_denial(command: str) -> str | None:
        normalized = " ".join(command.split())
        for label, pattern in BLOCKED_COMMAND_PATTERNS:
            if pattern.search(normalized):
                return f"Command blocked by security policy: {label}."
        return None

    @staticmethod
    def needs_secret_warning(path: Path) -> bool:
        return path.name.lower().endswith(SENSITIVE_WRITE_SUFFIXES) or path.name.startswith(".env")
