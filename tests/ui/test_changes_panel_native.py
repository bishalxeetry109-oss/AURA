"""Stage 10: native Kilo changes in the existing Changes panel."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.native_change_integrity import (
    NativeChangeLedger,
    records_from_review,
    verify_record,
)
from aura.core.native_change_review import review_permission_request
from aura.ui.widgets.changes_panel import ChangesPanel


def _record(root: Path, mode: str, tool_call_id: str, *, old: str, new: str):
    tool_call = {
        "toolCallId": tool_call_id,
        "kind": "edit",
        "content": [{"type": "diff", "path": str(root / "app.py"), "oldText": old, "newText": new}],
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
    record.approved_at = 1.0
    return record


def _panel(app_state, ledger: NativeChangeLedger) -> ChangesPanel:
    root = app_state.workspace.root
    return ChangesPanel(
        app_state.storage,
        str(root),
        native_records_provider=lambda: list(ledger.records),
    )


def test_panel_lists_records_for_current_workspace_only(qapp, app_state, tmp_path: Path) -> None:
    root = app_state.workspace.root
    (Path(root) / "app.py").write_text("one\n", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    (other / "app.py").write_text("one\n", encoding="utf-8")
    ledger = NativeChangeLedger()
    ledger.add([_record(Path(root), "interactive", "call_1", old="one\n", new="two\n")])
    ledger.add([_record(other, "interactive", "call_2", old="one\n", new="two\n")])
    panel = _panel(app_state, ledger)
    assert panel.native_list.count() == 1
    assert "call_1" not in panel.native_list.item(0).text()
    panel.deleteLater()


def test_panel_distinguishes_interactive_and_auto_allowed(qapp, app_state) -> None:
    root = app_state.workspace.root
    (Path(root) / "app.py").write_text("one\n", encoding="utf-8")
    ledger = NativeChangeLedger()
    ledger.add([_record(Path(root), "interactive", "call_1", old="one\n", new="two\n")])
    ledger.add([_record(Path(root), "trusted", "call_2", old="one\n", new="three\n")])
    panel = _panel(app_state, ledger)
    texts = [panel.native_list.item(i).text() for i in range(panel.native_list.count())]
    assert any("review" in text for text in texts)
    assert any("auto" in text for text in texts)
    panel.native_mode_filter.setCurrentIndex(panel.native_mode_filter.findData("auto"))
    assert panel.native_list.count() == 1
    assert "auto" in panel.native_list.item(0).text()
    panel.native_mode_filter.setCurrentIndex(panel.native_mode_filter.findData("interactive"))
    assert panel.native_list.count() == 1
    assert "review" in panel.native_list.item(0).text()
    panel.deleteLater()


def test_panel_status_filter_shows_problems(qapp, app_state) -> None:
    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("one\n", encoding="utf-8")
    ledger = NativeChangeLedger()
    good = _record(Path(root), "interactive", "call_1", old="one\n", new="two\n")
    bad = _record(Path(root), "trusted", "call_2", old="one\n", new="three\n")
    ledger.add([good, bad])
    target.write_text("two\n", encoding="utf-8")
    verify_record(good)
    target.write_text("different\n", encoding="utf-8")
    verify_record(bad)
    panel = _panel(app_state, ledger)
    panel.native_status_filter.setCurrentIndex(panel.native_status_filter.findData("problems"))
    assert panel.native_list.count() == 1
    assert "Mismatch" in panel.native_list.item(0).text()
    panel.deleteLater()


def test_rollback_restores_file_and_marks_rolled_back(qapp, app_state, monkeypatch) -> None:
    from aura.ui.qt import QMessageBox
    from aura.ui.widgets import changes_panel as module

    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("one\n", encoding="utf-8")
    ledger = NativeChangeLedger()
    record = _record(Path(root), "interactive", "call_1", old="one\n", new="two\n")
    record.backup_checkpoint_id = "cp_1"
    ledger.add([record])
    target.write_text("two\n", encoding="utf-8")
    verify_record(record)
    assert record.verification_status == "verified"

    panel = _panel(app_state, ledger)
    panel.native_list.setCurrentRow(0)
    assert panel.rollback_btn.isEnabled()
    monkeypatch.setattr(
        module.QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    panel.rollback_selected_native()
    assert target.read_text(encoding="utf-8") == "one\n"
    assert record.verification_status == "rolled_back"
    panel.deleteLater()


def test_rollback_refuses_conflicting_file(qapp, app_state, monkeypatch) -> None:
    from aura.ui.qt import QMessageBox
    from aura.ui.widgets import changes_panel as module

    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("one\n", encoding="utf-8")
    ledger = NativeChangeLedger()
    record = _record(Path(root), "trusted", "call_2", old="one\n", new="two\n")
    ledger.add([record])
    target.write_text("external edit\n", encoding="utf-8")
    verify_record(record)
    assert record.verification_status == "mismatch"
    warnings: list[tuple] = []
    monkeypatch.setattr(
        module.QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        module.QMessageBox,
        "warning",
        lambda *args, **kwargs: warnings.append(args),
    )
    panel = _panel(app_state, ledger)
    panel.native_list.setCurrentRow(0)
    panel.rollback_selected_native()
    assert target.read_text(encoding="utf-8") == "external edit\n"
    assert warnings
    assert record.verification_status == "mismatch"
    panel.deleteLater()


def test_selection_shows_details_and_diff(qapp, app_state) -> None:
    root = app_state.workspace.root
    (Path(root) / "app.py").write_text("one\n", encoding="utf-8")
    ledger = NativeChangeLedger()
    ledger.add([_record(Path(root), "trusted", "call_9", old="one\n", new="two\n")])
    panel = _panel(app_state, ledger)
    panel.native_list.setCurrentRow(0)
    summary = panel.summary.text()
    assert "app.py" in summary
    assert "auto-allowed" in summary
    assert "call_9" in summary
    assert "two" in panel.diff.toPlainText()
    panel.deleteLater()
