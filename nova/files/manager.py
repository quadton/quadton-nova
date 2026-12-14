"""Intelligent file management: organization plans, duplicates, recent files, undo."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nova.core.config import Settings
from nova.core.errors import NotFoundError, ToolError
from nova.security.policy import PermissionPolicy

CATEGORIES: dict[str, set[str]] = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".tiff", ".heic", ".avif"},
    "Documents": {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".epub", ".pages"},
    "Spreadsheets": {".xls", ".xlsx", ".ods", ".csv", ".tsv"},
    "Presentations": {".ppt", ".pptx", ".odp", ".key"},
    "Audio": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".wma", ".opus"},
    "Video": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".m4v"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"},
    "Code": {
        ".py", ".js", ".ts", ".tsx", ".jsx", ".rs", ".go", ".java", ".c", ".h", ".cpp",
        ".hpp", ".cs", ".rb", ".php", ".swift", ".kt", ".sh", ".ps1", ".sql", ".html", ".css",
    },
    "Data": {".json", ".yaml", ".yml", ".toml", ".xml", ".parquet", ".db", ".sqlite", ".sqlite3"},
    "Installers": {".exe", ".msi", ".dmg", ".pkg", ".deb", ".rpm", ".appimage", ".apk"},
}


def category_for(path: Path) -> str:
    suffix = path.suffix.lower()
    for name, suffixes in CATEGORIES.items():
        if suffix in suffixes:
            return name
    return "Other"


class FileManager:
    """Small-records interface, large behaviour: plan → approve → apply → undo."""

    def __init__(self, settings: Settings, policy: PermissionPolicy) -> None:
        self.settings = settings
        self.policy = policy
        self.journal_dir = settings.data_dir / "undo"
        self.journal_dir.mkdir(parents=True, exist_ok=True)

    # ---- organization ----------------------------------------------------
    def plan_organization(self, directory: Path, *, target: Path | None = None) -> list[dict[str, Any]]:
        base = target or directory
        plan: list[dict[str, Any]] = []
        for entry in sorted(directory.iterdir()):
            if entry.name.startswith(".") or not entry.is_file():
                continue
            category = category_for(entry)
            destination = base / category / entry.name
            if destination.exists():
                continue
            plan.append(
                {
                    "source": str(entry),
                    "destination": str(destination),
                    "category": category,
                    "size": entry.stat().st_size,
                }
            )
        return plan

    @staticmethod
    def describe_plan(plan: list[dict[str, Any]]) -> str:
        if not plan:
            return "Nothing to organize. The directory is already tidy."
        by_category: dict[str, list[dict]] = {}
        for item in plan:
            by_category.setdefault(item["category"], []).append(item)
        lines = [f"Organization plan: {len(plan)} file(s) in {len(by_category)} folder(s)."]
        for category, items in sorted(by_category.items()):
            lines.append(f"\n{category}/ ({len(items)})")
            for item in items[:20]:
                lines.append(f"  {Path(item['source']).name}")
            if len(items) > 20:
                lines.append(f"  … and {len(items) - 20} more")
        return "\n".join(lines)

    def apply_plan(self, plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
        operations: list[dict[str, Any]] = []
        for item in plan:
            source = Path(item["source"])
            destination = Path(item["destination"])
            if not source.exists() or destination.exists():
                continue
            # Both ends must stay inside the allowed roots.
            self.policy.guard_path(str(source))
            self.policy.guard_path(str(destination))
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(destination))
            operations.append({"action": "move", "source": str(source), "destination": str(destination)})
        if operations:
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
            (self.journal_dir / f"{stamp}.json").write_text(
                json.dumps({"created_at": datetime.now(UTC).isoformat(), "operations": operations}, indent=2),
                encoding="utf-8",
            )
        return operations

    def undo_last(self) -> dict[str, Any]:
        journals = sorted(self.journal_dir.glob("*.json"))
        if not journals:
            raise NotFoundError("There is nothing to undo.")
        journal = journals[-1]
        payload = json.loads(journal.read_text(encoding="utf-8"))
        restored = 0
        missing = 0
        for op in reversed(payload.get("operations", [])):
            source, destination = Path(op["source"]), Path(op["destination"])
            if destination.exists() and not source.exists():
                source.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(destination), str(source))
                restored += 1
            else:
                missing += 1
        journal.unlink()
        return {"restored": restored, "skipped": missing, "journal": journal.name}

    # ---- duplicates ------------------------------------------------------
    def find_duplicates(self, directory: Path, *, min_size: int = 1) -> list[list[dict[str, Any]]]:
        by_size: dict[int, list[Path]] = {}
        for path in directory.rglob("*"):
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                size = path.stat().st_size
            except OSError:
                continue
            if size < max(min_size, 1):
                continue
            by_size.setdefault(size, []).append(path)
        groups: list[list[dict[str, Any]]] = []
        for size, paths in by_size.items():
            if len(paths) < 2:
                continue
            by_hash: dict[str, list[dict[str, Any]]] = {}
            for path in paths:
                digest = self._hash(path)
                if digest is None:
                    continue
                by_hash.setdefault(digest, []).append(
                    {"path": str(path), "size": size, "sha256": digest}
                )
            groups.extend([g for g in by_hash.values() if len(g) > 1])
        groups.sort(key=lambda g: g[0]["size"] * len(g), reverse=True)
        return groups

    @staticmethod
    def _hash(path: Path) -> str | None:
        hasher = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    hasher.update(block)
        except OSError:
            return None
        return hasher.hexdigest()

    # ---- browsing --------------------------------------------------------
    def recent_files(self, limit: int = 25) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for root in self.settings.root_paths:
            if not root.exists():
                continue
            for path in root.rglob("*"):
                if path.name.startswith(".") or not path.is_file():
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                entries.append(
                    {
                        "path": str(path),
                        "name": path.name,
                        "size": stat.st_size,
                        "modified": stat.st_mtime,
                        "category": category_for(path),
                    }
                )
                if len(entries) > 5000:
                    break
        entries.sort(key=lambda e: e["modified"], reverse=True)
        for entry in entries:
            entry["modified"] = datetime.fromtimestamp(entry["modified"], UTC).isoformat()
        return entries[:limit]

    def delete_to_trash(self, path: Path) -> Path:
        trash = self.settings.data_dir / "trash"
        trash.mkdir(parents=True, exist_ok=True)
        target = trash / f"{path.name}.{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}"
        shutil.move(str(path), str(target))
        return target

    def resolve(self, raw: str) -> Path:
        try:
            return self.policy.guard_path(raw)
        except Exception as exc:  # noqa: BLE001
            raise ToolError(str(exc)) from exc
