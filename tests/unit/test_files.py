from __future__ import annotations

import os
from pathlib import Path

import pytest


def make_files(root: Path) -> None:
    for name in ("photo.jpg", "song.mp3", "report.pdf", "script.py", "archive.zip", "unknown.xyz"):
        (root / name).write_bytes(b"x" * (len(name) + 1))


async def test_organize_preview_apply_undo(services, tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    make_files(inbox)
    manager = services.files

    plan = manager.plan_organization(inbox)
    assert {item["category"] for item in plan} == {
        "Images", "Audio", "Documents", "Code", "Archives", "Other",
    }
    assert "Organization plan" in manager.describe_plan(plan)
    # Preview must not move anything.
    assert (inbox / "photo.jpg").exists()

    operations = manager.apply_plan(plan)
    assert len(operations) == len(plan)
    assert (inbox / "Images" / "photo.jpg").exists()
    assert (inbox / "Code" / "script.py").exists()

    undone = manager.undo_last()
    assert undone["restored"] == len(operations)
    assert (inbox / "photo.jpg").exists()


async def test_duplicates_found(services, tmp_path: Path) -> None:
    root = tmp_path / "dupes"
    root.mkdir()
    (root / "a.bin").write_bytes(b"same-content" * 10)
    (root / "b.bin").write_bytes(b"same-content" * 10)
    (root / "c.bin").write_bytes(b"different" * 10)
    groups = services.files.find_duplicates(root)
    assert len(groups) == 1
    assert {Path(item["path"]).name for item in groups[0]} == {"a.bin", "b.bin"}


async def test_organize_tool_requires_apply_flag(services, tmp_path: Path) -> None:
    inbox = tmp_path / "inbox2"
    inbox.mkdir()
    (inbox / "one.txt").write_text("x")
    preview = await services.tools.execute("fs_organize", {"directory": str(inbox)})
    assert preview.ok
    assert (inbox / "one.txt").exists()
    applied = await services.tools.execute(
        "fs_organize", {"directory": str(inbox), "apply": True}
    )
    assert applied.ok
    assert (inbox / "Documents" / "one.txt").exists()


async def test_recent_files(services, tmp_path: Path) -> None:
    target = tmp_path / "recent.txt"
    target.write_text("hello")
    os.utime(target, None)
    rows = services.files.recent_files(limit=10)
    assert any(row["name"] == "recent.txt" for row in rows)


@pytest.mark.parametrize("name,expected", [("x.PNG", "Images"), ("x.py", "Code"), ("x.zzz", "Other")])
def test_category_mapping(name: str, expected: str) -> None:
    from nova.files.manager import category_for

    assert category_for(Path(name)) == expected
