#!/usr/bin/env python3
"""Fail if a tracked source file contains something that looks like a real credential.

Test files and documentation are excluded because they contain deliberately fake
keys used to prove that NOVA rejects secrets. The scanner checks the working tree
of source code only; it is a guard, not a replacement for a full secret scanner.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = [
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9]{32,}\b")),
    ("OpenRouter key", re.compile(r"\bsk-or-v1-[A-Za-z0-9]{32,}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private key block", re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]

ALLOWED_PARTS = {
    "tests",
    "docs",
    "CHANGELOG.md",
    "README.md",
    "SECURITY.md",
    "ARCHITECTURE.md",
    "DEVELOPMENT.md",
    "CONTRIBUTING.md",
    "scripts/check_secrets.py",
    ".env.example",
    "config/nova.example.json",
}
SCAN_ROOTS = ["nova", "apps", "config", "scripts", ".devcontainer", ".github"]


def tracked_files() -> list[Path]:
    try:
        output = subprocess.check_output(["git", "ls-files"], text=True)
    except (OSError, subprocess.CalledProcessError):
        output = "\n".join(
            str(path) for root in SCAN_ROOTS for path in Path(root).rglob("*") if path.is_file()
        )
    return [Path(line) for line in output.splitlines() if line.strip()]


def main() -> int:
    findings: list[str] = []
    for path in tracked_files():
        text_path = str(path).replace("\\", "/")
        if any(part in text_path for part in ALLOWED_PARTS):
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2"}:
            continue
        if not path.exists() or path.stat().st_size > 2_000_000:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for label, pattern in PATTERNS:
            for match in pattern.finditer(content):
                fragment = match.group(0)
                findings.append(f"{path}: possible {label} ({fragment[:6]}…)")
    if findings:
        print("Potential credentials found:")
        for finding in findings:
            print(f"  - {finding}")
        return 1
    print("Secret scan passed: no credential patterns found in source files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
