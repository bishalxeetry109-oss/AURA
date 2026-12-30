"""Alt+F12 Peek Definition: inline glass preview with Open and Esc dismiss."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.code_editor import CodeEditor


class _StubLsp:
    def __init__(self, location: list[dict] | None) -> None:
        self.location = location or []

    def definition(self, path: str, line: int, column: int, timeout: float = 5.0):
        return self.location


def _setup(qapp, tmp_path: Path, location: list[dict] | None) -> CodeEditor:
    target = tmp_path / "defs.py"
    target.write_text(
        "def alpha():\n    return 1\n\n\ndef beta():\n    return alpha()\n",
        encoding="utf-8",
    )
    source = tmp_path / "main.py"
    source.write_text("x = alpha()\n", encoding="utf-8")
    editor = CodeEditor(str(source), engine="native")
    editor.resize(760, 480)
    editor.show()
    qapp.processEvents()
    if location:
        location[0]["uri"] = target.as_uri()
    editor._lsp_client = _StubLsp(location)
    return editor


def test_peek_shows_source_excerpt_and_opens(qapp, tmp_path: Path) -> None:
    location = [{"uri": "", "range": {"start": {"line": 0, "character": 0}}}]
    editor = _setup(qapp, tmp_path, location)
    assert editor.peek_definition(1, 5) is True
    peek = editor._definition_peek
    assert peek is not None and not peek.isHidden()
    assert "defs.py:1" in peek.title_label.text()
    preview = peek.preview.toPlainText()
    assert "def alpha():" in preview
    assert "def beta():" in preview

    seen: list[tuple[str, int, int]] = []
    editor.definition_reached.connect(lambda path, line, col: seen.append((path, line, col)))
    peek.open_btn.click()
    assert peek.isHidden()
    assert len(seen) == 1
    assert Path(seen[0][0]) == tmp_path / "defs.py"
    assert seen[0][1] == 1
    editor.close()


def test_peek_returns_false_when_no_definition(qapp, tmp_path: Path) -> None:
    editor = _setup(qapp, tmp_path, None)
    assert editor.peek_definition(1, 5) is False
    editor.close()


def test_peek_hides_when_cursor_moves(qapp, tmp_path: Path) -> None:
    location = [{"uri": "", "range": {"start": {"line": 0, "character": 0}}}]
    editor = _setup(qapp, tmp_path, location)
    assert editor.peek_definition(1, 5) is True
    assert not editor._definition_peek.isHidden()
    cursor = editor.editor.textCursor()
    cursor.setPosition(4)
    editor.editor.setTextCursor(cursor)
    assert editor._definition_peek.isHidden()
    editor.close()
