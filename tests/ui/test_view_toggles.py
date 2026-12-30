from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_word_wrap_toggle(qapp, tmp_path: Path):
    target = tmp_path / "sample.py"
    target.write_text("print('wrap me')\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    editor = win._active_editor()
    assert editor is not None
    initial = win.state.config_service.config.editor.word_wrap
    win._toggle_word_wrap()
    assert win.state.config_service.config.editor.word_wrap is (not initial)
    wrapped = win.state.config_service.config.editor.word_wrap
    assert editor.editor.lineWrapMode().name == ("WidgetWidth" if wrapped else "NoWrap")
    win._toggle_word_wrap()
    assert win.state.config_service.config.editor.word_wrap is initial
    win.close()


def test_editor_zoom_in_out_reset(qapp, tmp_path: Path):
    win = _window(tmp_path)
    win.show()
    editor = win.editor_tabs.new_untitled()
    qapp.processEvents()
    start = win.state.config_service.config.editor.font_size
    win._zoom_editor(1)
    assert win.state.config_service.config.editor.font_size == start + 1
    assert win.state.config_service.config.editor.font_size == editor.editor.font().pointSize()
    win._zoom_editor(-1)
    assert win.state.config_service.config.editor.font_size == start
    win._zoom_editor(5)
    assert win.state.config_service.config.editor.font_size == start + 5
    win._reset_zoom()
    assert win.state.config_service.config.editor.font_size == 11
    win.close()
