from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from nova.core.errors import PermissionDenied
from nova.tools.base import ToolContext


async def test_fs_write_read_roundtrip(services, tmp_path: Path) -> None:
    target = tmp_path / "docs" / "note.txt"
    write = await services.tools.execute("fs_write", {"path": str(target), "content": "hello nova"})
    assert write.ok, write.error
    read = await services.tools.execute("fs_read", {"path": str(target)})
    assert read.ok
    assert "hello nova" in read.output
    listing = await services.tools.execute("fs_list", {"path": str(tmp_path)})
    assert "docs" in listing.output


async def test_fs_write_outside_roots_is_denied(services) -> None:
    with pytest.raises(PermissionDenied):
        await services.tools.execute("fs_write", {"path": "/tmp/nova-outside.txt", "content": "x"})


async def test_fs_delete_moves_to_trash(services, tmp_path: Path) -> None:
    victim = tmp_path / "junk.txt"
    victim.write_text("bye")
    result = await services.tools.execute("fs_delete", {"path": str(victim)}, preapproved=True)
    assert result.ok
    assert not victim.exists()
    assert Path(result.data["trash_path"]).exists()


async def test_shell_command_runs_and_captures_output(services, tmp_path: Path) -> None:
    if os.name == "nt":
        pytest.skip("POSIX command")
    result = await services.tools.execute(
        "run_command", {"command": "echo nova-ok", "cwd": str(tmp_path)}
    )
    assert result.ok
    assert "nova-ok" in result.output


async def test_shell_blocked_command(services, tmp_path: Path) -> None:
    with pytest.raises(PermissionDenied):
        await services.tools.execute("run_command", {"command": "rm -rf /"})


async def test_unknown_tool_raises(services) -> None:
    from nova.core.errors import ToolError

    with pytest.raises(ToolError):
        await services.tools.execute("does_not_exist", {})


async def test_tool_argument_validation(services, tmp_path: Path) -> None:
    from nova.core.errors import ToolError

    with pytest.raises(ToolError):
        await services.tools.execute("fs_write", {"path": str(tmp_path / "a"), "content": 123})


async def test_git_flow(services, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    if not shutil_which("git"):
        pytest.skip("git not installed")
    result = await services.tools.execute("git_init", {"path": str(repo)})
    assert result.ok
    (repo / "README.md").write_text("# demo\n")
    await services.tools.execute("git_branch", {"repo": str(repo), "name": "feature/x"})
    status = await services.tools.execute("git_status", {"repo": str(repo)})
    assert "feature/x" in status.output
    commit = await services.tools.execute(
        "git_commit", {"repo": str(repo), "message": "Initial commit", "paths": ["-A"]}
    )
    assert commit.ok, commit.output
    log = await services.tools.execute("git_log", {"repo": str(repo)})
    assert "Initial commit" in log.output


async def test_web_fetch_is_not_available_offline(services) -> None:
    # A loopback target must be refused by the research guard regardless of network.
    result = await services.tools.execute("web_fetch", {"url": "http://127.0.0.1:9/secret"})
    assert not result.ok
    assert "private" in (result.error or "").lower() or "fetch" in (result.error or "").lower()


async def test_memory_tools(services) -> None:
    saved = await services.tools.execute(
        "memory_save", {"content": "The user prefers concise answers.", "kind": "preference"}
    )
    assert saved.ok
    found = await services.tools.execute("memory_search", {"query": "answers preference"})
    assert "concise" in found.output


async def test_screenshot_requires_backend(services) -> None:
    # The fake backend writes a file, so the tool succeeds and reports the path.
    result = await services.tools.execute("screenshot", {}, preapproved=True)
    assert result.ok
    assert Path(result.data["path"]).exists()


async def test_tool_context_requires_services() -> None:
    from nova.core.errors import CancelledError, ToolError

    context = ToolContext()
    with pytest.raises(ToolError):
        _ = context.bus
    event = asyncio.Event()
    event.set()
    context.cancel_event = event
    with pytest.raises(CancelledError):
        context.check_cancelled()


def shutil_which(name: str) -> str | None:
    import shutil

    return shutil.which(name)
