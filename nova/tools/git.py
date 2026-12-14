"""Git tools for the coding agent."""

from __future__ import annotations

import asyncio
from pathlib import Path

from nova.core.errors import ToolError
from nova.security.policy import RiskLevel
from nova.tools.base import Tool, ToolContext, ToolResult


async def _git(args: list[str], cwd: Path, timeout: float = 60.0) -> tuple[int, str]:
    import os

    env = os.environ.copy()
    env.setdefault("GIT_AUTHOR_NAME", "NOVA")
    env.setdefault("GIT_AUTHOR_EMAIL", "nova@localhost")
    env.setdefault("GIT_COMMITTER_NAME", "NOVA")
    env.setdefault("GIT_COMMITTER_EMAIL", "nova@localhost")
    process = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError:
        process.kill()
        raise ToolError("git command timed out") from None
    return process.returncode or 0, stdout.decode("utf-8", "replace")


def _repo(ctx: ToolContext, raw: str | None) -> Path:
    if ctx.services is None:
        raise ToolError("Tool context has no services")
    path = ctx.policy.guard_path(raw or ".", must_exist=True)
    while path != path.parent and not (path / ".git").exists():
        path = path.parent
    if not (path / ".git").exists():
        raise ToolError(f"No git repository found at or above '{raw or '.'}'")
    return path


class GitStatusTool(Tool):
    name = "git_status"
    description = "Show the working tree status and current branch."
    risk = RiskLevel.READ
    parameters = {"type": "object", "properties": {"repo": {"type": "string"}}}

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        repo = _repo(ctx, args.get("repo"))
        _, status = await _git(["status", "--short", "--branch"], repo)
        return ToolResult.success(status.strip() or "(clean)", repo=str(repo))


class GitDiffTool(Tool):
    name = "git_diff"
    description = "Show unstaged or staged changes."
    risk = RiskLevel.READ
    parameters = {
        "type": "object",
        "properties": {"repo": {"type": "string"}, "staged": {"type": "boolean"}},
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        repo = _repo(ctx, args.get("repo"))
        cmd = ["diff", "--stat", "--patch"]
        if args.get("staged"):
            cmd.insert(1, "--cached")
        _, diff = await _git(cmd, repo)
        return ToolResult.success(diff[:30_000] or "(no changes)", repo=str(repo))


class GitLogTool(Tool):
    name = "git_log"
    description = "Show recent commit history."
    risk = RiskLevel.READ
    parameters = {
        "type": "object",
        "properties": {"repo": {"type": "string"}, "limit": {"type": "integer"}},
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        repo = _repo(ctx, args.get("repo"))
        limit = min(int(args.get("limit", 15)), 100)
        _, log = await _git(["log", f"-{limit}", "--oneline", "--decorate"], repo)
        return ToolResult.success(log.strip() or "(no commits)")


class GitBranchTool(Tool):
    name = "git_branch"
    description = "List branches, or create/switch to a branch when 'name' is given."
    risk = RiskLevel.WRITE
    parameters = {
        "type": "object",
        "properties": {
            "repo": {"type": "string"},
            "name": {"type": "string", "description": "Create and switch to this branch."},
        },
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        repo = _repo(ctx, args.get("repo"))
        if args.get("name"):
            name = args["name"].strip()
            if not name or any(ch in name for ch in " ;&|$`"):
                raise ToolError("Invalid branch name")
            code, out = await _git(["checkout", "-B", name], repo)
            return ToolResult(ok=code == 0, output=out.strip(), error=None if code == 0 else out)
        _, out = await _git(["branch", "-a", "--no-color"], repo)
        return ToolResult.success(out.strip())


class GitCommitTool(Tool):
    name = "git_commit"
    description = "Stage the given paths (or all changes) and create a commit."
    risk = RiskLevel.WRITE
    parameters = {
        "type": "object",
        "properties": {
            "repo": {"type": "string"},
            "message": {"type": "string"},
            "paths": {"type": "array", "description": "Paths to stage; default all."},
        },
        "required": ["message"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        repo = _repo(ctx, args.get("repo"))
        message = args["message"].strip()
        if not message:
            raise ToolError("Commit message is empty")
        paths = args.get("paths") or ["-A"]
        code, out = await _git(["add", *paths], repo)
        if code != 0:
            return ToolResult.failure(f"git add failed: {out.strip()}")
        code, out = await _git(["commit", "-m", message], repo)
        return ToolResult(ok=code == 0, output=out.strip(), error=None if code == 0 else out.strip())


class GitInitTool(Tool):
    name = "git_init"
    description = "Initialise a git repository in a directory."
    risk = RiskLevel.WRITE
    parameters = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        if ctx.services is None:
            raise ToolError("Tool context has no services")
        path = ctx.policy.guard_path(args["path"])
        path.mkdir(parents=True, exist_ok=True)
        code, out = await _git(["init", "-b", "main"], path)
        return ToolResult(ok=code == 0, output=out.strip())


GIT_TOOLS = [GitStatusTool, GitDiffTool, GitLogTool, GitBranchTool, GitCommitTool, GitInitTool]
