"""D6 sessions sidebar polish: import/export buttons, footer counter,
clear-all with confirmation."""
from __future__ import annotations

import json

import pytest

try:
    import PySide6  # noqa: F401

    QT_BINDING = "PySide6"
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QEvent, QKeyEvent, Qt
from aura.ui.widgets import sessions_sidebar as ss


def _window(tmp_path, storage):
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    win.chat_panel.sessions_sidebar.refresh(storage, str(tmp_path))
    return win


def _fake_storage(tmp_path):
    """Minimal storage double backed by a JSON file."""
    path = tmp_path / "sessions.json"
    path.write_text("{}", encoding="utf-8")
    from aura.storage.db import SessionRecord

    records: dict[str, SessionRecord] = {}

    class Storage:
        def list_sessions(self, root):
            return list(records.values())

        def load_session(self, session_id):
            return records.get(session_id)

        def save_session(self, record):
            records[record.id] = record

        def delete_session(self, session_id):
            records.pop(session_id, None)

        def rename_session(self, session_id, title):
            records[session_id].title = title

        def set_session_pinned(self, session_id, pinned):
            records[session_id].pinned = pinned

        def set_session_archived(self, session_id, archived):
            records[session_id].archived = archived

    return Storage(), records


def test_footer_counts_sessions(qapp, tmp_path) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    records["s1"] = SessionRecord(
        id="s1", workspace_root=str(tmp_path), mode="agent", messages=[], updated_at=1.0, title="One"
    )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    assert sidebar.footer_label.text() == "1 session · stored locally"
    records["s2"] = SessionRecord(
        id="s2", workspace_root=str(tmp_path), mode="agent", messages=[], updated_at=2.0, title="Two"
    )
    sidebar.refresh(storage, str(tmp_path))
    assert sidebar.footer_label.text() == "2 sessions · stored locally"
    win.close()


def test_export_writes_json_payload(qapp, tmp_path, monkeypatch) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    records["s1"] = SessionRecord(
        id="s1",
        workspace_root=str(tmp_path),
        mode="agent",
        messages=[{"role": "user", "content": "hi"}],
        updated_at=1.0,
        title="One",
    )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    out = tmp_path / "out.json"
    monkeypatch.setattr(
        ss.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(out), "JSON (*.json)"))
    )
    sidebar._export_json()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert isinstance(payload, list) and len(payload) == 1
    assert payload[0]["id"] == "s1" and payload[0]["messages"] == [{"role": "user", "content": "hi"}]
    win.close()


def test_import_roundtrip_and_clear_all(qapp, tmp_path, monkeypatch) -> None:
    storage, records = _fake_storage(tmp_path)
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    src = tmp_path / "in.json"
    src.write_text(
        json.dumps(
            [
                {
                    "id": "imported",
                    "title": "Imported",
                    "mode": "agent",
                    "messages": [{"role": "user", "content": "x"}],
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        ss.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(src), "JSON (*.json)"))
    )
    sidebar._import_json()
    sidebar.refresh(storage, str(tmp_path))
    assert any(r.id == "imported" for r in sidebar._records)
    assert "imported" in records

    monkeypatch.setattr(
        ss.QMessageBox, "question", staticmethod(lambda *a, **k: ss.QMessageBox.StandardButton.Yes)
    )
    sidebar._clear_all()
    assert records == {}
    assert sidebar._active_id == ""
    win.close()


def test_clear_all_cancelled_keeps_sessions(qapp, tmp_path, monkeypatch) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    records["s1"] = SessionRecord(
        id="s1", workspace_root=str(tmp_path), mode="agent", messages=[], updated_at=1.0, title="One"
    )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    monkeypatch.setattr(
        ss.QMessageBox, "question", staticmethod(lambda *a, **k: ss.QMessageBox.StandardButton.No)
    )
    sidebar._clear_all()
    assert "s1" in records
    win.close()


def test_agent_sidebar_filters_archived_history_and_restores(qapp, tmp_path) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    records["live"] = SessionRecord(
        id="live", workspace_root=str(tmp_path), mode="agent", messages=[], updated_at=2.0, title="Live"
    )
    records["old"] = SessionRecord(
        id="old",
        workspace_root=str(tmp_path),
        mode="agent",
        messages=[],
        updated_at=1.0,
        title="Archived chat",
        archived=True,
    )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar

    assert set(sidebar._rows) == {"live"}
    assert sidebar._filter_buttons["archived"].text() == "Archived 1"
    assert sidebar.footer_label.text() == "1 session · stored locally"

    sidebar.set_filter("archived")
    qapp.processEvents()
    assert sidebar.current_filter() == "archived"
    assert set(sidebar._rows) == {"old"}
    assert "Archived" in sidebar._groups

    sidebar._set_archived(records["old"], False)
    sidebar.refresh(storage, str(tmp_path))
    qapp.processEvents()
    assert "old" not in sidebar._rows

    sidebar.set_filter("all")
    qapp.processEvents()
    assert {"live", "old"} <= set(sidebar._rows)
    assert sidebar._filter_buttons["archived"].text() == "Archived"
    win.close()


def test_select_all_toggle_and_bulk_archive(qapp, tmp_path) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    for idx in range(3):
        sid = f"s{idx}"
        records[sid] = SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=float(idx + 1),
            title=f"Chat {idx}",
        )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar

    assert not sidebar.is_selecting()
    assert not sidebar.select_bar.isVisible()
    sidebar.toggle_selection_mode()
    qapp.processEvents()
    assert sidebar.is_selecting()
    assert not sidebar.select_bar.isHidden()
    assert all(row.check.isVisibleTo(sidebar) for row in sidebar._rows.values())

    sidebar.toggle_select_all()
    assert set(sidebar._selected_ids) == {"s0", "s1", "s2"}
    assert sidebar.selection_label.text() == "3 chats selected"
    assert sidebar.select_all_button.text() == "Deselect all"
    assert all(row.is_checked() for row in sidebar._rows.values())

    sidebar.toggle_select_all()
    assert sidebar._selected_ids == set()
    assert sidebar.select_all_button.text() == "Select all"

    sidebar.toggle_select_all()
    sidebar._archive_selected()
    qapp.processEvents()
    assert all(record.archived for record in records.values())
    assert not sidebar.is_selecting()
    assert sidebar._selected_ids == set()
    win.close()


def test_bulk_delete_selected_chats(qapp, tmp_path, monkeypatch) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    for sid, title in (("keep", "Keep"), ("one", "One"), ("two", "Two")):
        records[sid] = SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=1.0,
            title=title,
        )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    sidebar.set_active("one")
    sidebar.toggle_selection_mode()
    sidebar._on_row_selection_toggled("one", True)
    sidebar._on_row_selection_toggled("two", True)
    assert sidebar.selection_label.text() == "2 chats selected"

    monkeypatch.setattr(
        ss.QMessageBox, "question", staticmethod(lambda *a, **k: ss.QMessageBox.StandardButton.No)
    )
    sidebar._delete_selected()
    assert {"keep", "one", "two"} <= set(records)

    monkeypatch.setattr(
        ss.QMessageBox, "question", staticmethod(lambda *a, **k: ss.QMessageBox.StandardButton.Yes)
    )
    sidebar._delete_selected()
    assert set(records) == {"keep"}
    assert sidebar._active_id == ""
    assert not sidebar.is_selecting()
    win.close()


def test_bulk_invert_selection(qapp, tmp_path) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    for idx, sid in enumerate(("a", "b", "c")):
        records[sid] = SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=float(idx + 1),
            title=sid,
        )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    sidebar._set_row_selected("a", True)
    sidebar._invert_selection()
    assert sidebar._selected_ids == {"b", "c"}
    assert not sidebar._rows["a"].is_checked()
    assert sidebar._rows["b"].is_checked()
    win.close()


def test_bulk_export_selected_writes_json(qapp, tmp_path, monkeypatch) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    for sid in ("a", "b"):
        records[sid] = SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[{"role": "user", "content": f"hi {sid}"}],
            updated_at=1.0,
            title=sid.upper(),
        )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    sidebar._set_row_selected("a", True)
    out = tmp_path / "selected.json"
    monkeypatch.setattr(
        ss.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "JSON (*.json)")),
    )
    sidebar._export_selected()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert [entry["id"] for entry in payload] == ["a"]
    assert payload[0]["messages"] == [{"role": "user", "content": "hi a"}]
    assert sidebar.footer_label.text() == "Exported 1 chat"
    win.close()


def test_bulk_copy_and_fork_selected_chats(qapp, tmp_path) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    records["a"] = SessionRecord(
        id="a",
        workspace_root=str(tmp_path),
        mode="agent",
        messages=[{"role": "user", "content": "hello"}, {"role": "assistant", "content": "world"}],
        updated_at=2.0,
        title="Alpha",
    )
    records["b"] = SessionRecord(
        id="b",
        workspace_root=str(tmp_path),
        mode="agent",
        messages=[],
        updated_at=1.0,
        title="Beta",
    )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar

    sidebar._set_row_selected("a", True)
    assert sidebar.is_selecting()
    assert sidebar._selected_ids == {"a"}
    assert sidebar._rows["a"].is_checked()
    assert sidebar.bulk_actions_button.isEnabled()

    ss.QApplication.clipboard().setText("")
    sidebar._copy_selected()
    copied = ss.QApplication.clipboard().text()
    assert "# Alpha" in copied
    assert "User: hello" in copied
    assert "Assistant: world" in copied

    before = set(records)
    sidebar._fork_selected()
    created = set(records) - before
    assert len(created) == 1
    assert records[next(iter(created))].title == "Alpha (Fork)"
    assert not sidebar.is_selecting()
    win.close()


def test_group_select_all_and_partial_state(qapp, tmp_path) -> None:
    import time

    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    for sid in ("a", "b", "c"):
        records[sid] = SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=time.time(),
            title=sid,
        )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    sidebar.toggle_selection_mode()
    qapp.processEvents()
    group = next(iter(sidebar._groups.values()))
    assert group.select_check.isVisibleTo(sidebar)
    assert group.select_check.checkState() == ss.QtCore.Qt.CheckState.Unchecked

    group.select_check.click()
    assert set(sidebar._selected_ids) == {"a", "b", "c"}
    assert group.select_check.checkState() == ss.QtCore.Qt.CheckState.Checked

    sidebar._set_row_selected("b", False)
    assert group.select_check.checkState() == ss.QtCore.Qt.CheckState.PartiallyChecked

    group.select_check.click()
    assert set(sidebar._selected_ids) == {"a", "b", "c"}

    group.select_check.click()
    assert sidebar._selected_ids == set()
    assert group.select_check.checkState() == ss.QtCore.Qt.CheckState.Unchecked
    win.close()


def test_shift_click_range_selection(qapp, tmp_path) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    for idx, sid in enumerate(("a", "b", "c")):
        records[sid] = SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=float(idx + 1),
            title=sid,
        )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    sidebar.toggle_selection_mode()
    ordered = [r.id for r in sidebar._visible_records]
    assert ordered == ["c", "b", "a"]

    sidebar._rows[ordered[0]].set_checked(True)
    sidebar._on_row_selection_toggled(ordered[0], True)
    sidebar._on_row_range_requested(ordered[2])
    assert set(sidebar._selected_ids) == {"a", "b", "c"}
    assert all(sidebar._rows[sid].is_checked() for sid in ordered)
    win.close()


def test_arrow_keys_move_between_rows(qapp, tmp_path) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    for idx, sid in enumerate(("a", "b", "c")):
        records[sid] = SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=float(idx + 1),
            title=sid,
        )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    ordered = [r.id for r in sidebar._visible_records]
    assert ordered == ["c", "b", "a"]

    sidebar._focus_adjacent_row(ordered[0], 1)
    assert win.focusWidget() is sidebar._rows[ordered[1]]
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.NoModifier)
    ss.QApplication.sendEvent(sidebar._rows[ordered[1]], event)
    assert win.focusWidget() is sidebar._rows[ordered[0]]
    win.close()


def test_shift_arrow_extends_selection_and_home_end(qapp, tmp_path) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    for idx, sid in enumerate(("a", "b", "c")):
        records[sid] = SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=float(idx + 1),
            title=sid,
        )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    sidebar.toggle_selection_mode()
    ordered = [r.id for r in sidebar._visible_records]
    sidebar._rows[ordered[0]].setFocus()

    down = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    ss.QApplication.sendEvent(sidebar._rows[ordered[0]], down)
    assert ordered[0] in sidebar._selected_ids
    assert ordered[1] in sidebar._selected_ids
    assert ordered[2] not in sidebar._selected_ids
    assert win.focusWidget() is sidebar._rows[ordered[1]]

    end = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_End, Qt.KeyboardModifier.NoModifier)
    ss.QApplication.sendEvent(sidebar._rows[ordered[1]], end)
    assert win.focusWidget() is sidebar._rows[ordered[2]]

    home = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Home, Qt.KeyboardModifier.NoModifier)
    ss.QApplication.sendEvent(sidebar._rows[ordered[2]], home)
    assert win.focusWidget() is sidebar._rows[ordered[0]]
    win.close()


def test_palette_commands_enter_selection_modes(qapp, tmp_path) -> None:
    storage, _records = _fake_storage(tmp_path)
    win = _window(tmp_path, storage)

    win._agent_select_messages()
    assert win.chat_panel.is_selecting_messages()
    win.chat_panel.exit_message_selection()

    win._agent_select_chats()
    assert win.chat_panel.sessions_sidebar.is_selecting()

    win._agent_select_history()
    assert win.history_page.is_selecting()
    win.close()


def test_select_all_respects_search_filter(qapp, tmp_path) -> None:
    storage, records = _fake_storage(tmp_path)
    from aura.storage.db import SessionRecord

    for sid, title in (("a", "Alpha fix"), ("b", "Beta fix"), ("c", "Unrelated")):
        records[sid] = SessionRecord(
            id=sid,
            workspace_root=str(tmp_path),
            mode="agent",
            messages=[],
            updated_at=1.0,
            title=title,
        )
    win = _window(tmp_path, storage)
    sidebar = win.chat_panel.sessions_sidebar
    sidebar.toggle_selection_mode()
    sidebar.search_edit.setText("fix")
    qapp.processEvents()
    assert sidebar.select_all_visible() == 2
    assert set(sidebar._selected_ids) == {"a", "b"}
    sidebar.cancel_selection()
    assert not sidebar.is_selecting()
    win.close()


def test_sessions_search_escape_clears(qapp, tmp_path) -> None:
    from aura.ui.qt import QEvent, QKeyEvent, Qt

    storage, _records = _fake_storage(tmp_path)
    win = _window(tmp_path, storage)
    try:
        sidebar = win.chat_panel.sessions_sidebar
        sidebar.search_edit.setText("hello")
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        assert sidebar.eventFilter(sidebar.search_edit, event) is True
        assert sidebar.search_edit.text() == ""
    finally:
        win.close()
