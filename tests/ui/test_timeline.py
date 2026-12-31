import subprocess
from pathlib import Path

import pytest

from aura.core.local_history import LocalHistory
from aura.integrations.git import GitAdapter


def test_timeline_rows_paint_as_glass_slabs(qapp):
    from aura.ui.widgets.timeline_view import TimelineView, _TimelineItemDelegate

    timeline = TimelineView()
    timeline.resize(360, 240)
    timeline.set_events(
        [
            {"kind": "git", "title": "Commit depth-of-field pass", "timestamp": 1_000.0},
            {"kind": "local", "title": "Local save", "timestamp": 2_000.0},
        ]
    )
    timeline.show()
    qapp.processEvents()
    try:
        assert isinstance(timeline.list.itemDelegate(), _TimelineItemDelegate)
        rest = timeline.list.viewport().grab().toImage()
        timeline.list.setCurrentRow(0)
        qapp.processEvents()
        selected = timeline.list.viewport().grab().toImage()
        assert not rest.isNull() and not selected.isNull()
        assert rest != selected
    finally:
        timeline.close()


def test_local_history_records_dedupes_and_orders(tmp_path: Path) -> None:
    history = LocalHistory(tmp_path / "history")
    target = tmp_path / "app.py"
    target.write_text("one\n", encoding="utf-8")
    first = history.record(target, "one\n")
    assert first is not None
    assert history.record(target, "one\n") is None
    second = history.record(target, "two\n")
    assert second is not None
    entries = history.entries(target)
    assert len(entries) == 2
    assert entries[0].timestamp >= entries[1].timestamp
    assert history.read(entries[0]) == "two\n"
    assert history.read(entries[1]) == "one\n"
    history.clear(target)
    assert history.entries(target) == []


def test_local_history_prunes_to_cap(tmp_path: Path) -> None:
    history = LocalHistory(tmp_path / "history")
    target = tmp_path / "big.txt"
    for index in range(45):
        history.record(target, f"line {index}\n")
    entries = history.entries(target)
    assert len(entries) == 40
    assert history.read(entries[0]) == "line 44\n"


def test_git_file_history_lists_commits(tmp_path: Path) -> None:
    try:
        subprocess.run(["git", "--version"], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not installed")
    env = {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "PATH": __import__("os").environ.get("PATH", ""),
    }
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, env=env, check=True)
    target = tmp_path / "app.py"
    target.write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, env=env, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "first"], cwd=tmp_path, env=env, check=True)
    target.write_text("x = 2\n", encoding="utf-8")
    subprocess.run(["git", "commit", "-qam", "second"], cwd=tmp_path, env=env, check=True)
    adapter = GitAdapter(tmp_path)
    commits = adapter.file_log("app.py")
    assert [commit["subject"] for commit in commits] == ["second", "first"]
    assert adapter.file_at_rev("app.py", commits[-1]["hash"]).strip() == "x = 1"
