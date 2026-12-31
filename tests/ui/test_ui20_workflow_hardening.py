from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import data_dir
from aura.core.state import AppState
from aura.storage.db import Storage
from aura.ui.main_window import MainWindow


def _state(base: Path) -> AppState:
    state = AppState()
    state.config_service.path = base / "config.json"
    state.storage = Storage(base / "state.db")
    state.initialize()
    return state


def _window(base: Path) -> MainWindow:
    win = MainWindow(_state(base))
    win.show()
    return win


def test_editor_tabs_restore_after_close_with_empty_split_groups(qapp, tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("AURA_DATA_DIR", str(data))
    ws = tmp_path / "project"
    ws.mkdir()
    first = ws / "first.py"
    second = ws / "second.py"
    first.write_text("one = 1\n", encoding="utf-8")
    second.write_text("two = 2\n", encoding="utf-8")

    win = _window(tmp_path)
    win.open_workspace(str(ws))
    qapp.processEvents()
    win.editor_tabs.open_file(str(first))
    win.editor_tabs.open_file(str(second))
    qapp.processEvents()
    assert win.editor_tabs.count() == 2
    win.close()
    qapp.processEvents()

    assert (data_dir() / "editor_session.json").is_file()

    restored = _window(tmp_path)
    qapp.processEvents()
    names = [
        Path(restored.editor_tabs.widget(i).path).name
        for i in range(restored.editor_tabs.count())
    ]
    assert names == ["first.py", "second.py"]
    assert Path(restored.editor_tabs.current_editor().path).name == "second.py"
    restored.close()
    qapp.processEvents()


def test_multiroot_workspace_restores_and_new_workspace_replaces_it(qapp, tmp_path):
    roots = []
    for name in ("one", "two", "three"):
        root = tmp_path / name
        root.mkdir()
        roots.append(root)
    one, two, three = roots

    win = _window(tmp_path)
    win.open_workspace(str(one))
    win.open_additional_workspace(str(two))
    qapp.processEvents()
    assert [Path(r).name for r in win.state.workspace.roots] == ["one", "two"]
    win.close()
    qapp.processEvents()

    restored = _window(tmp_path)
    qapp.processEvents()
    assert [Path(r).name for r in restored.state.workspace.roots] == ["one", "two"]
    assert Path(restored.state.workspace.root).name == "one"

    restored.open_workspace(str(three))
    qapp.processEvents()
    assert [Path(r).name for r in restored.state.workspace.roots] == ["three"]
    assert Path(restored.state.workspace.root).name == "three"
    restored.close()
    qapp.processEvents()


def test_restore_keeps_existing_secondary_root_when_primary_is_missing(qapp, tmp_path):
    one = tmp_path / "one"
    two = tmp_path / "two"
    one.mkdir()
    two.mkdir()
    win = _window(tmp_path)
    win.open_workspace(str(one))
    win.open_additional_workspace(str(two))
    win.close()
    qapp.processEvents()
    cfg = win.state.config_service.config
    missing = str(tmp_path / "gone")
    cfg.last_workspace = missing
    cfg.workspace_roots = [missing, str(two)]
    win.state.config_service.save()

    restored = _window(tmp_path)
    qapp.processEvents()
    assert [Path(r).name for r in restored.state.workspace.roots] == ["two"]
    restored.close()
    qapp.processEvents()


def test_closing_all_tabs_clears_saved_session(qapp, tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("AURA_DATA_DIR", str(data))
    ws = tmp_path / "project"
    ws.mkdir()
    target = ws / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")

    win = _window(tmp_path)
    win.open_workspace(str(ws))
    qapp.processEvents()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    win.editor_tabs.close_all(force=True)
    win.close()
    qapp.processEvents()

    restored = _window(tmp_path)
    qapp.processEvents()
    assert restored.editor_tabs.count() == 0
    restored.close()
    qapp.processEvents()
