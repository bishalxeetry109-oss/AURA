"""Stage 10: ledger persistence, bounds and permission-mode classification."""
from __future__ import annotations

from pathlib import Path

from aura.core.native_change_integrity import (
    NativeChangeLedger,
    NativeChangeRecord,
    records_from_review,
)
from aura.core.native_change_review import review_permission_request


def _record(root: Path, tool_call_id: str = "call_1", mode: str = "interactive") -> NativeChangeRecord:
    tool_call = {
        "toolCallId": tool_call_id,
        "kind": "edit",
        "content": [
            {
                "type": "diff",
                "path": str(root / "app.py"),
                "oldText": "one\n",
                "newText": "two\n",
            }
        ],
    }
    review = review_permission_request(tool_call, root)
    record = records_from_review(
        review,
        change_set_id="",
        workspace_root=root,
        session_id="s1",
        tool_call_id=tool_call_id,
    )[0]
    record.permission_mode = mode
    return record


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "app.py").write_text("one\n", encoding="utf-8")
    return root


def test_permission_mode_classifies_auto_allowed(tmp_path: Path) -> None:
    root = _root(tmp_path)
    assert not _record(root, mode="interactive").auto_allowed
    assert _record(root, mode="trusted").auto_allowed
    assert _record(root, mode="advanced").auto_allowed
    assert _record(root, mode="auto_approve").auto_allowed


def test_ledger_save_load_round_trip(tmp_path: Path) -> None:
    root = _root(tmp_path)
    ledger = NativeChangeLedger()
    record = _record(root, mode="trusted")
    record.approved_at = 100.0
    ledger.add([record])
    path = tmp_path / "data" / "native_changes.json"
    assert ledger.save(path)
    loaded = NativeChangeLedger.load(path)
    assert len(loaded.records) == 1
    restored = loaded.records[0]
    assert restored.path == "app.py"
    assert restored.permission_mode == "trusted"
    assert restored.proposed_hash == record.proposed_hash
    assert restored.approved_at == 100.0


def test_ledger_load_missing_or_corrupt_file_is_empty(tmp_path: Path) -> None:
    assert NativeChangeLedger.load(tmp_path / "missing.json").records == []
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert NativeChangeLedger.load(broken).records == []


def test_ledger_prune_keeps_newest_records(tmp_path: Path) -> None:
    root = _root(tmp_path)
    ledger = NativeChangeLedger()
    for index in range(12):
        record = _record(root, tool_call_id=f"call_{index}", mode="trusted")
        record.verification_status = "verified"
        record.completed_at = float(index)
        ledger.records.append(record)
    ledger.prune(max_records=5)
    assert len(ledger.records) == 5
    assert sorted(item.completed_at for item in ledger.records) == [7.0, 8.0, 9.0, 10.0, 11.0]
