from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_editor_language_override_updates_highlighter(qapp):
    editor = CodeEditor(None, engine="native")
    assert editor.language_mode() == ""
    editor.set_text("def foo():\n    return 1\n")
    editor.set_language_mode("python")
    assert editor.language_mode() == "python"
    assert editor._highlighter is not None
    assert editor._highlighter.lexer_alias() == "python"
    editor.set_language_mode("plaintext")
    assert editor._highlighter.lexer_alias() == "text"
    editor.close()


def test_status_bar_language_mode_quick_pick(qapp, tmp_path: Path):
    target = tmp_path / "notes.txt"
    target.write_text("def hello():\n    pass\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    assert win.lang_label.text() == "Plain Text"

    win._apply_language_mode("python")
    assert win.lang_label.text() == "Python"
    editor = win._active_editor()
    assert editor is not None and editor.language_mode() == "python"
    assert editor._highlighter.lexer_alias() == "python"

    win._apply_language_mode("plaintext")
    assert win.lang_label.text() == "Plain Text"
    assert editor.language_mode() == "plaintext"
    win.close()
