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


def test_editor_save_eol_and_encoding_roundtrip(qapp, tmp_path: Path):
    target = tmp_path / "crlf.txt"
    target.write_bytes(b"one\r\ntwo\r\n")
    editor = CodeEditor(str(target), engine="native")
    assert editor.eol() == "\r\n"
    assert editor.encoding_name() == "utf-8"
    editor.set_text("a = 1\nb = 2")
    editor.set_eol("\r\n")
    editor.save()
    assert target.read_bytes() == b"a = 1\r\nb = 2"
    editor.close()

    target2 = tmp_path / "utf16.txt"
    editor2 = CodeEditor(None, engine="native")
    editor2.set_text("hello\nworld")
    editor2.set_encoding("utf-16")
    editor2.save(str(target2))
    assert target2.read_bytes().decode("utf-16") == "hello\nworld"

    reloaded = CodeEditor(str(target2), engine="native")
    assert reloaded.encoding_name() == "utf-16"
    assert reloaded.text() == "hello\nworld"
    reloaded.close()
    editor2.close()


def test_status_bar_meta_updates(qapp, tmp_path: Path):
    target = tmp_path / "sample.py"
    target.write_bytes(b"print(1)\n")
    win = _window(tmp_path)
    win.show()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    assert win.encoding_label.text() == "UTF-8"
    assert win.eol_label.text() == "LF"

    win._apply_eol("\r\n")
    assert win.eol_label.text() == "CRLF"
    assert win._active_editor().eol() == "\r\n"
    win._apply_eol("\n")
    assert win.eol_label.text() == "LF"

    win._apply_encoding("utf-16")
    assert win.encoding_label.text() == "UTF-16 LE"
    assert win._active_editor().encoding_name() == "utf-16"
    win._apply_encoding("utf-8")
    assert win.encoding_label.text() == "UTF-8"

    win._apply_indent(2, True)
    assert win.indent_label.text() == "Tabs: 2"
    assert win._active_editor().uses_tabs() is True
    assert win._active_editor().tab_width() == 2
    assert win.state.config_service.config.editor.tab_width == 2
    win._apply_indent(4, False)
    assert win.indent_label.text() == "Spaces: 4"
    win.close()
