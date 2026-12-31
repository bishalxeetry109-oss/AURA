"""Multi-select chats on the full-page Saved Chat Sessions history view."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.storage.db import SessionRecord
from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt
from aura.ui.widgets import session_history as sh


def _fake_storage(records):
    class Storage:
        def list_sessions(self, root):
            return list(records.values())

        def load_session(self, session_id):
            return records.get(session_id)

        def save_session(self, record):
            records[record.id] = record

        def delete_session(self, session_id):
            records.pop(session_id, None)

        def set_session_archived(self, session_id, archived):
            records[session_id].archived = bool(archived)

    return Storage()


def _page(tmp_path, records, qapp):
    storage = _fake_storage(records)
    page = sh.SessionHistoryPage()
    page.refresh(storage, str(tmp_path))
    return page


def test_history_select_all_toggle_and_checks(qapp, tmp_path) -> None:
    records = {
        sid: SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[{"role": "user", "content": f"hi {sid}"}],
            updated_at=float(idx + 1),
            title=sid.upper(),
        )
        for idx, sid in enumerate(("a", "b", "c"))
    }
    page = _page(tmp_path, records, qapp)
    assert not page.is_selecting()
    assert page.select_bar.isHidden()

    page.toggle_selection_mode()
    assert page.is_selecting()
    assert not page.select_bar.isHidden()
    assert page.list.count() == 3
    assert all(page.list.item(i).data(sh.SELECTABLE_ROLE) for i in range(3))

    assert page.select_all_visible() == 3
    assert page.selection_label.text() == "3 chats selected"
    assert page.select_all_button.text() == "Deselect all"
    assert all(page.list.item(i).checkState() == sh.Qt.CheckState.Checked for i in range(3))

    page.list.item(0).setCheckState(sh.Qt.CheckState.Unchecked)
    assert page.selection_label.text() == "2 chats selected"
    assert page.select_all_button.text() == "Select all"
    assert len(page.selected_records()) == 2

    page.toggle_select_all()
    assert page.selection_label.text() == "3 chats selected"
    page.toggle_select_all()
    assert page.selection_label.text() == "0 chats selected"

    page.toggle_selection_mode()
    assert not page.is_selecting()
    assert page.select_bar.isHidden()
    qapp.processEvents()
    assert not page.list.item(0).data(sh.SELECTABLE_ROLE)
    page.close()


def test_history_context_select_enters_selection_mode(qapp, tmp_path) -> None:
    records = {
        sid: SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=float(idx + 1),
            title=sid.upper(),
        )
        for idx, sid in enumerate(("a", "b"))
    }
    page = _page(tmp_path, records, qapp)
    assert not page.is_selecting()
    page._set_record_selected("a", True)
    assert page.is_selecting()
    assert page._selected_ids == {"a"}
    assert page.list.item(1).checkState() == Qt.CheckState.Checked
    page._set_record_selected("a", False)
    assert page._selected_ids == set()
    page.close()


def test_history_invert_selection(qapp, tmp_path) -> None:
    records = {
        sid: SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=1.0,
            title=sid.upper(),
        )
        for sid in ("a", "b", "c")
    }
    page = _page(tmp_path, records, qapp)
    page._set_record_selected("a", True)
    page._invert_selection()
    assert page._selected_ids == {"b", "c"}
    assert page.selection_label.text() == "2 chats selected"
    page.close()


def test_history_export_selected_json(qapp, tmp_path, monkeypatch) -> None:
    import json

    records = {
        sid: SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[{"role": "user", "content": sid}],
            updated_at=1.0,
            title=sid.upper(),
        )
        for sid in ("a", "b")
    }
    page = _page(tmp_path, records, qapp)
    page._set_record_selected("a", True)
    out = tmp_path / "selected.json"
    monkeypatch.setattr(
        sh.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "JSON (*.json)")),
    )
    page._export_selected()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert [entry["id"] for entry in payload] == ["a"]
    assert payload[0]["messages"] == [{"role": "user", "content": "a"}]
    assert page.subtitle.text() == "Exported 1 chat"
    page.close()


def test_history_keyboard_select_all_space_and_escape(qapp, tmp_path) -> None:
    records = {
        sid: SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=float(idx + 1),
            title=sid.upper(),
        )
        for idx, sid in enumerate(("a", "b", "c"))
    }
    page = _page(tmp_path, records, qapp)
    page.set_selection_mode(True)

    select_all = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
    )
    QApplication.sendEvent(page.list, select_all)
    assert page.selection_label.text() == "3 chats selected"

    page.list.setCurrentRow(0)
    space = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(page.list, space)
    assert page.selection_label.text() == "2 chats selected"

    escape = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(page.list, escape)
    assert not page.is_selecting()
    assert page.select_bar.isHidden()
    page.close()


def test_history_bulk_copy_fork_archive_and_delete(qapp, tmp_path, monkeypatch) -> None:
    records = {
        sid: SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[{"role": "user", "content": f"hello {sid}"}],
            updated_at=float(idx + 1),
            title=sid.upper(),
        )
        for idx, sid in enumerate(("a", "b", "c"))
    }
    page = _page(tmp_path, records, qapp)
    page.set_selection_mode(True)
    page.select_all_visible()
    page.list.item(0).setCheckState(sh.Qt.CheckState.Unchecked)
    page.list.item(1).setCheckState(sh.Qt.CheckState.Unchecked)

    copied = page.selected_transcripts_text()
    assert "# A" in copied and "User: hello a" in copied

    before = set(records)
    page._fork_selected()
    assert len(set(records) - before) == 1
    assert any(r.title == "A (Fork)" for r in records.values())
    assert not page.is_selecting()

    page.set_selection_mode(True)
    page.select_all_visible()
    page._archive_selected()
    qapp.processEvents()
    assert records["a"].archived and records["b"].archived and records["c"].archived

    page._set_filter("archived")
    page.set_selection_mode(True)
    page.select_all_visible()
    monkeypatch.setattr(
        sh.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: sh.QMessageBox.StandardButton.Yes),
    )
    page._delete_selected()
    qapp.processEvents()
    assert records == {}

    page._set_filter("all")
    page.set_selection_mode(True)
    page.select_all_visible()
    monkeypatch.setattr(
        sh.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: sh.QMessageBox.StandardButton.No),
    )
    page._delete_selected()
    assert records == {}
    page.close()
