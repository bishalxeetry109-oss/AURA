"""Change tracker uses stat-only baselines and reads only changed files."""
from __future__ import annotations

from aura.core.change_tracker import AgentChangeTracker
from aura.storage.checkpoints import CheckpointManager


def test_finalize_detects_modified_created_and_deleted(tmp_path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "keep.py").write_text("KEEP = 1\n", encoding="utf-8")
    (root / "edit.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "gone.py").write_text("GONE = 1\n", encoding="utf-8")

    tracker = AgentChangeTracker(
        None, CheckpointManager(tmp_path / "checkpoints")
    )
    task_id = tracker.start_task(root)
    (root / "edit.py").write_text("VALUE = 2\n", encoding="utf-8")
    (root / "new.py").write_text("NEW = 1\n", encoding="utf-8")
    (root / "gone.py").unlink()

    records = {record.file_path: record for record in tracker.finalize_task(task_id, root)}
    assert set(records) == {"edit.py", "new.py", "gone.py"}
    edit = records["edit.py"]
    assert edit.change_type == "modified"
    assert edit.original_content.replace("\r\n", "\n") == "VALUE = 1\n"
    assert edit.new_content.replace("\r\n", "\n") == "VALUE = 2\n"
    assert records["new.py"].change_type == "created"
    assert records["gone.py"].change_type == "deleted"
    assert records["gone.py"].original_content.replace("\r\n", "\n") == "GONE = 1\n"


def test_finalize_without_changes_reads_no_file_contents(tmp_path, monkeypatch) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    for index in range(25):
        (root / f"f{index}.py").write_text(f"x = {index}\n", encoding="utf-8")

    tracker = AgentChangeTracker(
        None, CheckpointManager(tmp_path / "checkpoints")
    )
    task_id = tracker.start_task(root)
    reads: list[str] = []
    original_read_bytes = type(root).read_bytes

    def counting_read_bytes(self):  # noqa: ANN001
        reads.append(str(self))
        return original_read_bytes(self)

    monkeypatch.setattr(type(root), "read_bytes", counting_read_bytes)
    assert tracker.finalize_task(task_id, root) == []
    assert reads == []
