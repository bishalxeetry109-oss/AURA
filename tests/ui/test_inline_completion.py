"""Ghost-text widget behaviour: Tab accepts, Esc dismisses, guards drop stale results."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import Qt, QTextCursor
from aura.ui.widgets.code_editor import CodeEditorWidget


class _KeyStub:
    def __init__(self, key: int, text: str = "") -> None:
        self._key = key
        self._text = text
        self.accepted = False

    def key(self) -> int:
        return self._key

    def text(self) -> str:
        return self._text

    def modifiers(self):
        return Qt.KeyboardModifier.NoModifier

    def accept(self) -> None:
        self.accepted = True


def _editor_with_ghost(qapp, ghost: str = "a + b") -> CodeEditorWidget:
    editor = CodeEditorWidget()
    editor.show()
    editor.setPlainText("def add(a, b):\n    return ")
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    editor.setTextCursor(cursor)
    editor._ghost_text = ghost
    return editor


def test_tab_accepts_ghost_text(qapp) -> None:
    editor = _editor_with_ghost(qapp)
    stub = _KeyStub(int(Qt.Key.Key_Tab))
    editor.keyPressEvent(stub)
    assert editor.toPlainText().endswith("return a + b")
    assert editor.ghost_text == ""
    assert stub.accepted


def test_escape_dismisses_ghost_text(qapp) -> None:
    editor = _editor_with_ghost(qapp)
    stub = _KeyStub(int(Qt.Key.Key_Escape))
    editor.keyPressEvent(stub)
    assert editor.toPlainText().endswith("return ")
    assert editor.ghost_text == ""
    assert stub.accepted


def test_stale_anchor_result_is_dropped(qapp) -> None:
    editor = _editor_with_ghost(qapp, ghost="")
    generation = editor._completion_controller.generation
    editor._completion_anchor = (generation, 9999)  # cursor is not at 9999
    editor._on_completion_finished(generation, "a + b")
    assert editor.ghost_text == ""


def test_suppressed_completion_never_shows(qapp) -> None:
    editor = _editor_with_ghost(qapp, ghost="")
    editor.configure_completion(True, "qwen2.5-coder:1.5b", "http://127.0.0.1:11434", suppressed=lambda: True)
    generation = editor._completion_controller.generation
    editor._completion_anchor = (generation, editor.textCursor().position())
    editor._on_completion_finished(generation, "a + b")
    assert editor.ghost_text == ""
    editor._request_completion()
    assert editor._completion_worker is None
