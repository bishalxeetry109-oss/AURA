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
