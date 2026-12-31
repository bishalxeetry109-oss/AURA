from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QTextCursor
from aura.ui.widgets.code_editor import CodeEditor


def test_debug_hover_word_under_pointer(qapp, tmp_path: Path) -> None:
    target = tmp_path / "app.py"
    target.write_text("def add(a, b):\n    total = a + b\n    return total\n", encoding="utf-8")
    editor = CodeEditor(str(target), engine="native")
    editor.resize(720, 320)
    editor.show()
    qapp.processEvents()
    widget = editor.editor
    block = widget.document().findBlockByNumber(2)
    cursor = QTextCursor(block)
    cursor.setPosition(block.position() + 12)
    point = widget.cursorRect(cursor).center()
    assert widget._debug_word_at_point(point) == "total"
    editor.set_debug_variables({"total": "9"})
    assert widget._debug_variables == {"total": "9"}
    editor.set_debug_variables({"total": "9"}, 3)
    assert widget._debug_line == 3
    assert widget.debug_inline_text("    return total + total") == "total = 9"
    assert widget.debug_inline_text("    return other") == ""
    editor.set_debug_variables({})
    assert widget._debug_variables == {}
    assert widget.debug_inline_text("return total") == ""
    editor.close()
