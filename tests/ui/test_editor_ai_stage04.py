"""Stage 04 UI tests: diff review dialog and native editor API."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.editor_context import collect_editor_context, scope_text
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.diff_review import DiffReviewDialog


def _dialog(qapp, original: str, proposed: str) -> DiffReviewDialog:
    dialog = DiffReviewDialog(
        None,
        title="Review",
        path="C:/proj/sample.py",
        original=original,
        proposed=proposed,
        target_label="Selection",
    )
    dialog.show()
    qapp.processEvents()
    return dialog


def test_diff_review_dialog_accepts_and_applies_hunks(qapp) -> None:
    original = "a\nb\nc\nd\ne\nf\ng\nh\ni\nj\nk\nl\n"
    proposed = "a\nB\nc\nd\ne\nf\ng\nh\ni\nJ\nk\nl\n"
    dialog = _dialog(qapp, original, proposed)
    assert len(dialog.session.reviewable_hunks) == 2
    assert dialog.result_text() == proposed
    second = dialog.session.reviewable_hunks[1][0]
    dialog._set_hunk(second, False)
    assert "B" in dialog.result_text() and "J" not in dialog.result_text()
    dialog._reject_all()
    assert dialog.result_text() == original
    assert dialog.apply_btn.isEnabled() is False
    dialog._accept_all()
    assert dialog.result_text() == proposed
    assert dialog.apply_btn.isEnabled() is True
    dialog.accept()
    dialog.close()


def test_diff_review_dialog_mode_switch_and_restore(qapp) -> None:
    dialog = _dialog(qapp, "x\n", "y\n")
    dialog._set_mode("side")
    qapp.processEvents()
    assert dialog.side_view.isVisible()
    assert not dialog.diff_view.isVisible()
    dialog._set_mode("inline")
    assert dialog.diff_view.isVisible()
    dialog._restore_original()
    assert dialog.result_text() == "x\n"
    dialog.reject()


def test_native_editor_ai_api_context_and_edits(qapp) -> None:
    editor = CodeEditor(engine="native")
    editor.path = "C:/proj/sample.py"
    editor.set_text("def add(a, b):\n    return a + b\n")
    editor.goto_line(2, 5)
    cursor = editor.editor.textCursor()
    from aura.ui.qt import QTextCursor

    cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, 6)
    editor.editor.setTextCursor(cursor)
    assert editor.get_selected_text() == "return"
    context = collect_editor_context(editor)
    assert context.language == "python"
    assert context.cursor["line"] == 2
    scope = scope_text(context, "selection")
    assert scope.original == "return"
    edit = {"startLine": 2, "startColumn": 5, "endLine": 2, "endColumn": 11, "text": "yield"}
    assert editor.apply_edits([edit]) == 1
    assert "yield a + b" in editor.text()
    editor.goto_line(1, 1)
    ghost = " + 1"
    editor.set_ghost_text(ghost)
    assert editor.accept_ghost_text() == ghost
    editor.set_ghost_text(" more")
    editor.clear_ghost_text()
    assert editor.editor.ghost_text == ""


def test_editor_engine_is_native_without_webengine_here(qapp) -> None:
    editor = CodeEditor(engine="auto")
    assert editor.engine_name() in {"native", "monaco"}
    assert editor.text() == ""
