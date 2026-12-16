"""Unit tests for stored session history."""
from __future__ import annotations

import time
from pathlib import Path

from aura.storage.db import SessionRecord, Storage


def _record(session_id: str, root: str, text: str, role: str = "user") -> SessionRecord:
    return SessionRecord(
        id=session_id,
        workspace_root=root,
        mode="code",
        messages=[
            {"role": "system", "content": "sys"},
            {"role": role, "content": text},
        ],
    )


def test_list_sessions_newest_first_with_time(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    root = str(tmp_path)
    storage.save_session(_record("old", root, "first task"))
    time.sleep(0.02)
    storage.save_session(_record("new", root, "second task"))

    records = storage.list_sessions(root)
    assert [r.id for r in records] == ["new", "old"]
    assert all(r.updated_at > 0 for r in records)
    assert records[0].messages[1]["content"] == "second task"


def test_sessions_are_scoped_to_project(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    storage.save_session(_record("a", str(tmp_path / "one"), "x"))
    storage.save_session(_record("b", str(tmp_path / "two"), "y"))
    assert [r.id for r in storage.list_sessions(str(tmp_path / "one"))] == ["a"]


def test_delete_session_removes_it(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    storage.save_session(_record("gone", str(tmp_path), "task"))
    storage.delete_session("gone")
    assert storage.list_sessions(str(tmp_path)) == []
