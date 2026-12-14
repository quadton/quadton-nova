"""Filesystem tools. Every path goes through the permission policy's path guard."""

from __future__ import annotations

import hashlib
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nova.core.errors import ToolError
from nova.security.policy import RiskLevel
from nova.tools.base import Tool, ToolContext, ToolResult

MAX_READ_BYTES = 400_000
TEXT_SUFFIXES = {
    ".txt", ".md", ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".html", ".css", ".scss", ".rs", ".go", ".java", ".c", ".h", ".cpp",
    ".hpp", ".cs", ".sh", ".bash", ".zsh", ".ps1", ".sql", ".xml", ".csv", ".log", ".env",
}


def _guard(ctx: ToolContext, raw: str, *, must_exist: bool = False) -> Path:
    if ctx.services is None:
        raise ToolError("Tool context has no services")
    return ctx.policy.guard_path(raw, must_exist=must_exist)


def _entry(path: Path) -> dict[str, Any]:
    try:
        stat = path.stat()
    except OSError:
        return {"name": path.name, "path": str(path), "error": "unreadable"}
    return {
        "name": path.name,
        "path": str(path),
        "is_dir": path.is_dir(),
        "size": stat.st_size,
        "modified": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
    }


class FsListTool(Tool):
    name = "fs_list"
    description = "List the entries of a directory (name, type, size, modified time)."
    risk = RiskLevel.READ
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Directory to list."},
            "include_hidden": {"type": "boolean", "description": "Include dotfiles."},
            "limit": {"type": "integer", "description": "Maximum entries (default 200)."},
        },
        "required": ["path"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        directory = _guard(ctx, args["path"], must_exist=True)
        if not directory.is_dir():
            raise ToolError(f"'{directory}' is not a directory")
        limit = min(int(args.get("limit", 200)), 2000)
        include_hidden = bool(args.get("include_hidden", False))
        entries = []
        for child in sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if not include_hidden and child.name.startswith("."):
                continue
            entries.append(_entry(child))
            if len(entries) >= limit:
                break
        lines = [
            f"{'DIR ' if e.get('is_dir') else 'FILE'} {e['name']}"
            + ("" if e.get("is_dir") else f"  ({e.get('size', 0)} bytes)")
            for e in entries
        ]
        return ToolResult.success("\n".join(lines) or "(empty directory)", path=str(directory), entries=entries)


class FsReadTool(Tool):
    name = "fs_read"
    description = "Read a text file. Returns numbered lines and truncates very large files."
    risk = RiskLevel.READ
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "start_line": {"type": "integer", "description": "1-based first line."},
            "end_line": {"type": "integer", "description": "1-based last line."},
        },
        "required": ["path"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        path = _guard(ctx, args["path"], must_exist=True)
        if not path.is_file():
            raise ToolError(f"'{path}' is not a file")
        if path.suffix.lower() not in TEXT_SUFFIXES and path.stat().st_size > 1_000_000:
            raise ToolError("Refusing to read a large binary file. Use fs_info for metadata.")
        raw = path.read_bytes()[:MAX_READ_BYTES]
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("utf-8", "replace")
        lines = text.splitlines()
        start = max(int(args.get("start_line", 1)), 1)
        end = min(int(args.get("end_line", len(lines) or 1)), len(lines))
        if end < start:
            start, end = 1, min(len(lines), 400)
        selected = lines[start - 1 : end]
        body = "\n".join(f"{start + i:>5}  {line}" for i, line in enumerate(selected))
        note = ""
        if path.stat().st_size > MAX_READ_BYTES:
            note = f"\n[file is {path.stat().st_size} bytes; only the first {MAX_READ_BYTES} were read]"
        return ToolResult.success(
            body + note, path=str(path), total_lines=len(lines), shown=(start, end)
        )


class FsWriteTool(Tool):
    name = "fs_write"
    description = (
        "Create or overwrite a text file inside the allowed roots. The previous version "
        "is backed up under data/backups so the change can be undone."
    )
    risk = RiskLevel.WRITE
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "content": {"type": "string"},
            "create_dirs": {"type": "boolean"},
        },
        "required": ["path", "content"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        path = _guard(ctx, args["path"])
        if ctx.services and ctx.policy.needs_secret_warning(path):
            raise ToolError(
                f"Refusing to overwrite secret file '{path.name}'. Edit secrets by hand."
            )
        if args.get("create_dirs", True):
            path.parent.mkdir(parents=True, exist_ok=True)
        backup: str | None = None
        if path.exists():
            backups = ctx.services.settings.data_dir / "backups" if ctx.services else Path("data/backups")
            backups.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
            target = backups / f"{path.name}.{stamp}.bak"
            shutil.copy2(path, target)
            backup = str(target)
        tmp = path.with_name(f".{path.name}.nova-tmp")
        tmp.write_text(args["content"], encoding="utf-8")
        tmp.replace(path)
        return ToolResult.success(
            f"Wrote {len(args['content'])} characters to {path}", path=str(path), backup=backup
        )


class FsMoveTool(Tool):
    name = "fs_move"
    description = "Move or rename a file or directory."
    risk = RiskLevel.WRITE
    parameters = {
        "type": "object",
        "properties": {"source": {"type": "string"}, "destination": {"type": "string"}},
        "required": ["source", "destination"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        source = _guard(ctx, args["source"], must_exist=True)
        destination = _guard(ctx, args["destination"])
        if destination.exists():
            raise ToolError(f"Destination '{destination}' already exists")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))
        return ToolResult.success(f"Moved {source} -> {destination}", source=str(source), destination=str(destination))


class FsCopyTool(Tool):
    name = "fs_copy"
    description = "Copy a file or directory."
    risk = RiskLevel.WRITE
    parameters = {
        "type": "object",
        "properties": {"source": {"type": "string"}, "destination": {"type": "string"}},
        "required": ["source", "destination"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        source = _guard(ctx, args["source"], must_exist=True)
        destination = _guard(ctx, args["destination"])
        if destination.exists():
            raise ToolError(f"Destination '{destination}' already exists")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, destination)
        else:
            shutil.copy2(source, destination)
        return ToolResult.success(f"Copied {source} -> {destination}")


class FsDeleteTool(Tool):
    name = "fs_delete"
    description = (
        "Delete a file or directory. Files are moved to data/trash first so the action "
        "can be undone; nothing is erased permanently."
    )
    risk = RiskLevel.DESTRUCTIVE
    force_approval = True
    parameters = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        path = _guard(ctx, args["path"], must_exist=True)
        if ctx.services is None:
            raise ToolError("Tool context has no services")
        trash = ctx.services.settings.data_dir / "trash"
        trash.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        target = trash / f"{path.name}.{stamp}"
        shutil.move(str(path), str(target))
        return ToolResult.success(
            f"Moved '{path}' to trash ({target}). It can still be restored.", trash_path=str(target)
        )


class FsMkdirTool(Tool):
    name = "fs_mkdir"
    description = "Create a directory (parents included)."
    risk = RiskLevel.WRITE
    parameters = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        path = _guard(ctx, args["path"])
        path.mkdir(parents=True, exist_ok=True)
        return ToolResult.success(f"Directory ready: {path}", path=str(path))


class FsSearchTool(Tool):
    name = "fs_search"
    description = "Search files by name glob and/or content regex under a directory."
    risk = RiskLevel.READ
    parameters = {
        "type": "object",
        "properties": {
            "directory": {"type": "string"},
            "pattern": {"type": "string", "description": "Glob for file names, e.g. '*.py'."},
            "content_regex": {"type": "string", "description": "Optional regex matched per line."},
            "max_results": {"type": "integer"},
        },
        "required": ["directory"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        import re

        root = _guard(ctx, args["directory"], must_exist=True)
        if not root.is_dir():
            raise ToolError(f"'{root}' is not a directory")
        pattern = args.get("pattern") or "*"
        regex = re.compile(args["content_regex"]) if args.get("content_regex") else None
        limit = min(int(args.get("max_results", 100)), 500)
        matches: list[dict[str, Any]] = []
        for path in root.rglob(pattern):
            if len(matches) >= limit:
                break
            if not path.is_file() or path.stat().st_size > 1_000_000:
                continue
            if regex is None:
                matches.append({"path": str(path)})
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                if regex.search(line):
                    matches.append({"path": str(path), "line": number, "text": line.strip()[:300]})
                    break
        lines = [f"{m['path']}" + (f":{m['line']}: {m['text']}" if "line" in m else "") for m in matches]
        return ToolResult.success(
            "\n".join(lines) or "(no matches)", count=len(matches), truncated=len(matches) >= limit
        )


class FsInfoTool(Tool):
    name = "fs_info"
    description = "Show size, timestamps, permissions and SHA-256 of a file or directory."
    risk = RiskLevel.READ
    parameters = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        path = _guard(ctx, args["path"], must_exist=True)
        stat = path.stat()
        digest = None
        if path.is_file() and stat.st_size <= 200_000_000:
            hasher = hashlib.sha256()
            with path.open("rb") as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    hasher.update(block)
            digest = hasher.hexdigest()
        data = {
            "path": str(path),
            "is_dir": path.is_dir(),
            "size": stat.st_size,
            "mode": oct(stat.st_mode),
            "modified": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            "created": datetime.fromtimestamp(stat.st_ctime, UTC).isoformat(),
            "sha256": digest,
        }
        return ToolResult.success("\n".join(f"{k}: {v}" for k, v in data.items()), **data)


class FsOrganizeTool(Tool):
    name = "fs_organize"
    description = (
        "Plan or apply an organization of a directory into typed subfolders. "
        "Without apply=true it only returns the plan."
    )
    risk = RiskLevel.WRITE
    parameters = {
        "type": "object",
        "properties": {
            "directory": {"type": "string"},
            "apply": {"type": "boolean", "description": "Execute the plan."},
        },
        "required": ["directory"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        if ctx.services is None:
            raise ToolError("Tool context has no services")
        directory = _guard(ctx, args["directory"], must_exist=True)
        plan = ctx.services.files.plan_organization(directory)
        if not args.get("apply"):
            return ToolResult.success(ctx.services.files.describe_plan(plan), plan=plan)
        operations = ctx.services.files.apply_plan(plan)
        return ToolResult.success(
            ctx.services.files.describe_plan(plan) + f"\n\nApplied {len(operations)} operation(s).",
            operations=operations,
        )


class FsDuplicatesTool(Tool):
    name = "fs_duplicates"
    description = "Find duplicate files in a directory by content hash."
    risk = RiskLevel.READ
    parameters = {
        "type": "object",
        "properties": {
            "directory": {"type": "string"},
            "min_size": {"type": "integer", "description": "Ignore files smaller than this."},
        },
        "required": ["directory"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        if ctx.services is None:
            raise ToolError("Tool context has no services")
        directory = _guard(ctx, args["directory"], must_exist=True)
        groups = ctx.services.files.find_duplicates(directory, min_size=int(args.get("min_size", 1)))
        wasted = sum(g[0]["size"] * (len(g) - 1) for g in groups)
        lines = [f"{len(g)} copies ({g[0]['size']} bytes each):" for g in groups]
        for group in groups:
            lines.append("  " + "\n  ".join(item["path"] for item in group))
        summary = f"{len(groups)} duplicate group(s), {wasted} bytes reclaimable."
        return ToolResult.success(summary + "\n" + "\n".join(lines), groups=groups, reclaimable=wasted)


FILESYSTEM_TOOLS = [
    FsListTool,
    FsReadTool,
    FsWriteTool,
    FsMoveTool,
    FsCopyTool,
    FsDeleteTool,
    FsMkdirTool,
    FsSearchTool,
    FsInfoTool,
    FsOrganizeTool,
    FsDuplicatesTool,
]
