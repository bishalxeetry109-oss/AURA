"""VS Code-style Explorer tree: row density and expand/collapse behaviour."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.widgets.project_explorer import _ExplorerItemDelegate


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_explorer_uses_native_disclosure_and_animation(qapp, tmp_path: Path) -> None:
    ws = tmp_path / "proj"
    (ws / "src").mkdir(parents=True)
    (ws / "src" / "main.py").write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.explorer.set_root(str(ws))
    win.show()
    qapp.processEvents()

    tree = win.explorer.tree
    assert tree.rootIsDecorated()
    assert tree.isAnimated()
    assert tree.indentation() == 14
    src_index = win.explorer.proxy.mapFromSource(win.explorer.model.index(str(ws / "src")))
    assert src_index.isValid()
    assert tree.visualRect(src_index).height() == _ExplorerItemDelegate.ROW_HEIGHT
    win.close()


def test_explorer_row_height_matches_vscode_density(qapp, tmp_path: Path) -> None:
    ws = tmp_path / "proj"
    ws.mkdir()
    (ws / "a.py").write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.explorer.set_root(str(ws))
    win.show()
    qapp.processEvents()
    tree = win.explorer.tree
    index = win.explorer.proxy.mapFromSource(win.explorer.model.index(str(ws / "a.py")))
    assert tree.visualRect(index).height() == _ExplorerItemDelegate.ROW_HEIGHT
    win.close()


def test_explorer_shows_filter_empty_hint(qapp, tmp_path: Path) -> None:
    ws = tmp_path / "proj"
    ws.mkdir()
    (ws / "a.py").write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.explorer.set_root(str(ws))
    win.show()
    qapp.processEvents()
    win.explorer.filter_edit.setText("zzzz-no-match")
    qapp.processEvents()
    assert not win.explorer.filter_empty.isHidden()
    win.explorer.filter_edit.setText("")
    qapp.processEvents()
    assert win.explorer.filter_empty.isHidden()
    win.close()


def test_explorer_escape_clears_filter(qapp, tmp_path: Path) -> None:
    from aura.ui.qt import QEvent, QKeyEvent, Qt

    ws = tmp_path / "proj"
    ws.mkdir()
    (ws / "a.py").write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.explorer.set_root(str(ws))
    win.show()
    qapp.processEvents()
    win.explorer.filter_edit.setText("zzzz-no-match")
    qapp.processEvents()
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert win.explorer.eventFilter(win.explorer.filter_edit, event) is True
    qapp.processEvents()
    assert win.explorer.filter_edit.text() == ""
    assert win.explorer.filter_empty.isHidden()
    win.close()
