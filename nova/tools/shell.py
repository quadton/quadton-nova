"""Terminal execution tools with validation, timeouts and process tracking."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

from nova.core.errors import ToolError
from nova.security.policy import RiskLevel
from nova.tools.base import Tool, ToolContext, ToolResult


def _guard_cwd(ctx: ToolContext, raw: str | None) -> Path:
    if ctx.services is None:
        raise ToolError("Tool context has no services")
    base = raw or str(Path.home())
    path = ctx.policy.guard_path(base, must_exist=True)
    if not path.is_dir():
        raise ToolError(f"Working directory '{path}' is not a directory")
    return path


async def _run_process(
    command: str, cwd: Path, timeout: float, *, env: dict[str, str] | None = None
) -> tuple[int, str]:
    creationflags = 0
    kwargs: dict = {}
    if os.name == "nt":
        creationflags = getattr(asyncio.subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    process = await asyncio.create_subprocess_shell(
        command,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env or os.environ.copy(),
        creationflags=creationflags,
        **kwargs,
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError:
        try:
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(os.getpgid(process.pid), 9)
        finally:
            raise ToolError(f"Command timed out after {timeout:.0f}s and was stopped.") from None
    return process.returncode or 0, stdout.decode("utf-8", "replace")


class RunCommandTool(Tool):
    name = "run_command"
    description = (
        "Run a shell command inside the allowed roots. Returns exit code and combined output. "
        "Dangerous commands are blocked by the security policy."
    )
    risk = RiskLevel.EXECUTE
    timeout = 180.0
    parameters = {
        "type": "object",
        "properties": {
            "command": {"type": "string"},
            "cwd": {"type": "string", "description": "Working directory."},
            "timeout": {"type": "integer", "description": "Seconds, max 300."},
        },
        "required": ["command"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        command = args["command"].strip()
        if not command:
            raise ToolError("Command is empty")
        denied = ctx.policy.command_denial(command)
        if denied:
            raise ToolError(denied)
        cwd = _guard_cwd(ctx, args.get("cwd"))
        timeout = min(float(args.get("timeout", 60)), 300.0)
        ctx.check_cancelled()
        code, output = await _run_process(command, cwd, timeout)
        ctx.check_cancelled()
        limit = ctx.services.settings.max_tool_output if ctx.services else 20_000
        if len(output) > limit:
            output = output[-limit:] + f"\n…[output truncated to last {limit} chars]"
        return ToolResult(
            ok=code == 0,
            output=f"$ {command}\n(exit {code})\n{output}".strip(),
            error=None if code == 0 else f"Command exited with code {code}",
            data={"exit_code": code, "cwd": str(cwd), "command": command},
        )


class PythonRunTool(Tool):
    name = "python_run"
    description = (
        "Run a Python 3 snippet in an isolated interpreter (no site packages, temp cwd) "
        "and return its output. Use for quick checks, not for the user's project."
    )
    risk = RiskLevel.EXECUTE
    timeout = 120.0
    parameters = {
        "type": "object",
        "properties": {
            "code": {"type": "string"},
            "timeout": {"type": "integer"},
        },
        "required": ["code"],
    }

    async def run(self, args: dict, ctx: ToolContext) -> ToolResult:
        code = args["code"]
        if not code.strip():
            raise ToolError("Code is empty")
        timeout = min(float(args.get("timeout", 30)), 120.0)
        base = ctx.services.settings.data_dir if ctx.services else Path(tempfile.gettempdir())
        workdir = Path(tempfile.mkdtemp(prefix="nova-run-", dir=str(base if base.exists() else None)))
        script = workdir / "snippet.py"
        script.write_text(code, encoding="utf-8")
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONIOENCODING": "utf-8",
            "HOME": str(workdir),
        }
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")
            env["TEMP"] = str(workdir)
        try:
            code_out, output = await _run_process(
                f'"{sys.executable}" -I "{script}"', workdir, timeout, env=env
            )
        finally:
            ctx.check_cancelled()
        limit = ctx.services.settings.max_tool_output if ctx.services else 20_000
        return ToolResult(
            ok=code_out == 0,
            output=output[-limit:],
            error=None if code_out == 0 else f"Python exited with code {code_out}",
            data={"exit_code": code_out, "workdir": str(workdir)},
        )


SHELL_TOOLS = [RunCommandTool, PythonRunTool]
