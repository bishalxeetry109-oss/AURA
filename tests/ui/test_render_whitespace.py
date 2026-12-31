from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.editor_tabs import EditorTabs


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_render_whitespace_toggle_and_repaint(qapp, tmp_path: Path) -> None:
    target = tmp_path / "app.py"
    target.write_text("def f():\n\treturn 1  + 2\n", encoding="utf-8")
    editor = CodeEditor(str(target), engine="native")
    editor.resize(640, 300)
    editor.show()
    qapp.processEvents()
    assert editor.renders_whitespace() is False
    editor.set_render_whitespace(True)
    assert editor.renders_whitespace() is True
    editor.editor.repaint()
    qapp.processEvents()
    editor.set_render_whitespace(False)
    assert editor.renders_whitespace() is False
    assert editor.shows_rulers() is False
    editor.set_rulers(True)
    assert editor.shows_rulers() is True
    editor.editor.repaint()
    qapp.processEvents()
    editor.set_rulers(False)
    assert editor.shows_rulers() is False
    editor.close()


def test_render_whitespace_propagates_to_tabs(qapp, tmp_path: Path) -> None:
    first = tmp_path / "a.py"
    first.write_text("x = 1\n", encoding="utf-8")
    tabs = EditorTabs()
    tabs._engine_mode = "native"
    editor = tabs.open_file(str(first))
    assert editor is not None
    tabs.set_render_whitespace(True)
    assert editor.renders_whitespace() is True
    tabs.close()
