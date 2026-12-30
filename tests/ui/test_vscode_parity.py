from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_vscode_menu_structure(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    titles = [action.text().replace("&", "") for action in win.menuBar().actions()]
    for expected in ("File", "Edit", "Selection", "View", "Go", "Run", "Terminal", "Help"):
        assert expected in titles
    win.close()


def test_open_editors_and_navigation_history(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    a = tmp_path / "a.py"
    b = tmp_path / "b.py"
    a.write_text("x = 1\n", encoding="utf-8")
    b.write_text("y = 2\n", encoding="utf-8")
    win.editor_tabs.open_file(str(a))
    win.editor_tabs.open_file(str(b))
    qapp.processEvents()

    names = [Path(entry[1]).name for entry in win.open_editors._entries]
    assert names == ["a.py", "b.py"]
    assert win.editor_tabs.go_back()
    assert Path(win.editor_tabs.current_editor().path).name == "a.py"
    assert win.editor_tabs.go_forward()
    assert Path(win.editor_tabs.current_editor().path).name == "b.py"

    win.editor_tabs.close_all(force=True)
    qapp.processEvents()
    assert win.open_editors._entries == []
    win.close()


def test_editor_line_operations(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    target = tmp_path / "ops.py"
    target.write_text("a = 1\nb = 2\n", encoding="utf-8")
    editor = win.editor_tabs.open_file(str(target))
    editor.goto_line(2)
    editor.toggle_line_comment()
    assert editor.text() == "a = 1\n# b = 2\n"
    editor.toggle_line_comment()
    assert editor.text() == "a = 1\nb = 2\n"
    editor.duplicate_line()
    assert editor.text() == "a = 1\nb = 2\nb = 2\n"
    editor.goto_line(1)
    editor.move_line(False)
    assert editor.text() == "b = 2\na = 1\nb = 2\n"
    editor.save()
    win.editor_tabs.close_all(force=True)
    win.close()


def test_status_bar_language_meta_and_panel_tabs(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    target = tmp_path / "meta.py"
    target.write_text("value = 1\n", encoding="utf-8", newline="\n")
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    assert win._panel_tabs.tabText(0).startswith("Problems")
    assert win._panel_tabs.tabText(1) == "Output"
    assert win._panel_tabs.tabText(2) == "Terminal"
    assert win.encoding_label.text() == "UTF-8"
    assert win.eol_label.text() == "LF"
    assert win.indent_label.text().startswith("Spaces:")
    assert win.lang_label.text() == "Python"
    assert "0" in win.problems_label.text()
    win.close()


def test_zen_mode_hides_and_restores_chrome(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    assert win.titlebar.isVisible()
    win._toggle_zen_mode()
    qapp.processEvents()
    assert win._zen_mode
    assert not win.titlebar.isVisible()
    assert not win.nav_rail.isVisible()
    assert not win.statusBar().isVisible()
    win._toggle_zen_mode()
    qapp.processEvents()
    assert not win._zen_mode
    assert win.titlebar.isVisible()
    assert win.nav_rail.isVisible()
    assert win.statusBar().isVisible()
    win.close()
