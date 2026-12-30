"""Stage 09: approved native Kilo changes are verified against disk."""
from __future__ import annotations

import hashlib
from pathlib import Path

from aura.core.native_change_integrity import (
    NativeChangeLedger,
    NativeChangeRecord,
    check_baseline,
    content_hash,
    records_from_review,
    rollback_record,
    verify_record,
)
from aura.core.native_change_review import review_permission_request
from aura.storage.checkpoints import CheckpointManager


def _review(path: str, old: str, new: str, root: Path):
    tool_call = {
        "toolCallId": "call_1",
        "kind": "edit",
        "content": [{"type": "diff", "path": path, "oldText": old, "newText": new}],
    }
    return review_permission_request(tool_call, root)


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "app.py").write_text("def foo():\n    return 1\n", encoding="utf-8")
    return root


def _edit_record(root: Path) -> NativeChangeRecord:
    review = _review(
        str(root / "app.py"),
        "def foo():\n    return 1\n",
        "def bar():\n    return 1\n",
        root,
    )
    records = records_from_review(
        review, change_set_id="cs_1", workspace_root=root, session_id="s1", tool_call_id="call_1"
    )
    return records[0]


def test_content_hash_normalises_newlines() -> None:
    assert content_hash("a\r\nb\r\n") == content_hash("a\nb\n")


def test_records_carry_provenance_and_hashes(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    assert record.path == "app.py"
    assert record.workspace_root == str(root)
    assert record.change_set_id == "cs_1"
    assert record.session_id == "s1"
    assert record.tool_call_id == "call_1"
    assert record.original_hash == content_hash("def foo():\n    return 1\n")
    assert record.proposed_hash == content_hash("def bar():\n    return 1\n")
    assert record.verification_status == "pending"


def test_baseline_holds_for_untouched_original(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    assert check_baseline(record) == (True, "")


def test_baseline_fails_after_external_change(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    (root / "app.py").write_text("changed by another process\n", encoding="utf-8")
    ok, why = check_baseline(record)
    assert not ok
    assert "changed on disk" in why


def test_baseline_fails_when_file_deleted(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    (root / "app.py").unlink()
    assert check_baseline(record)[0] is False


def test_baseline_for_create_requires_missing_target(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    review = _review(str(root / "notes.txt"), "", "hello", root)
    record = records_from_review(
        review, change_set_id="cs_1", workspace_root=root, tool_call_id="call_1"
    )[0]
    assert record.operation == "create"
    assert check_baseline(record)[0] is True
    (root / "notes.txt").write_text("existing\n", encoding="utf-8")
    assert check_baseline(record)[0] is False


def test_exact_write_is_verified(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    (root / "app.py").write_text("def bar():\n    return 1\n", encoding="utf-8")
    verify_record(record)
    assert record.verification_status == "verified"
    assert record.actual_hash == record.proposed_hash
    assert record.completed_at > 0


def test_different_content_is_a_mismatch(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    (root / "app.py").write_text("def bar():\n    return 42\n", encoding="utf-8")
    verify_record(record)
    assert record.verification_status == "mismatch"
    assert "differs from the approved content" in record.verification_detail
    assert record.actual_hash != record.proposed_hash


def test_write_that_did_not_land_is_unchanged(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    verify_record(record)
    assert record.verification_status == "unchanged"


def test_deleted_target_is_missing(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    (root / "app.py").unlink()
    verify_record(record)
    assert record.verification_status == "missing"


def test_rollback_restores_original_after_approved_write(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    (root / "app.py").write_text("def bar():\n    return 1\n", encoding="utf-8")
    ok, detail = rollback_record(record)
    assert ok
    assert (root / "app.py").read_text(encoding="utf-8") == "def foo():\n    return 1\n"


def test_rollback_refuses_to_overwrite_external_change(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    (root / "app.py").write_text("independent edit\n", encoding="utf-8")
    ok, detail = rollback_record(record)
    assert not ok
    assert "conflict" in detail
    assert (root / "app.py").read_text(encoding="utf-8") == "independent edit\n"


def test_rollback_removes_created_file(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    review = _review(str(root / "notes.txt"), "", "hello", root)
    record = records_from_review(
        review, change_set_id="cs_1", workspace_root=root, tool_call_id="call_1"
    )[0]
    (root / "notes.txt").write_text("hello", encoding="utf-8")
    ok, detail = rollback_record(record)
    assert ok
    assert not (root / "notes.txt").exists()


def test_pre_write_backup_matches_original(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    manager = CheckpointManager(tmp_path / "data")
    checkpoint_id = manager.create(
        label="Pre-write", project_root=root, files=[Path("app.py")]
    )
    checkpoint = manager.get(checkpoint_id)
    assert checkpoint is not None
    manifest = checkpoint.files
    assert manifest[0].sha256
    assert manifest[0].sha256 == hashlib.sha256((root / "app.py").read_bytes()).hexdigest()
    stored = manager.stored_path(checkpoint_id, "app.py")
    assert stored.read_text(encoding="utf-8") == "def foo():\n    return 1\n"
    # Kilo writes, verification fails, and the checkpoint restores the original.
    (root / "app.py").write_text("def bar():\n    return 1\n", encoding="utf-8")
    assert manager.restore_file(checkpoint_id, Path("app.py"))
    assert (root / "app.py").read_text(encoding="utf-8") == "def foo():\n    return 1\n"


def test_ledger_verifies_only_matching_tool_call(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    ledger = NativeChangeLedger()
    ledger.add([record])
    (root / "app.py").write_text("def bar():\n    return 1\n", encoding="utf-8")
    assert ledger.verify_tool_call("other") == []
    assert record.verification_status == "pending"
    verified = ledger.verify_tool_call("call_1")
    assert len(verified) == 1
    assert record.verification_status == "verified"
    assert ledger.verify_tool_call("call_1") == []


def test_ledger_pending_filters_by_session(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    record = _edit_record(root)
    ledger = NativeChangeLedger()
    ledger.add([record])
    assert ledger.verify_pending(session_id="other-session") == []
    assert record.verification_status == "pending"
    assert len(ledger.verify_pending(session_id="s1")) == 1
    assert record.verification_status == "unchanged"
