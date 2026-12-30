"""Scroll-edge light: editor content fades as it slides under the viewport rim."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.code_editor import CodeEditorWidget


def _build_editor(qapp, lines: int = 400) -> CodeEditorWidget:
    editor = CodeEditorWidget()
    editor.setPlainText("\n".join(f"value_{i} = print('line {i} of the scroll edge test')" for i in range(lines)))
    editor.resize(560, 340)
    editor.show()
    qapp.processEvents()
    return editor


def _frame(editor: CodeEditorWidget, qapp):
    editor.viewport().update()
    qapp.processEvents()
    return editor.viewport().grab().toImage()


def test_scrolled_editor_draws_top_and_bottom_edge_fades(qapp) -> None:
    editor = _build_editor(qapp)
    try:
        bar = editor.verticalScrollBar()
        assert bar.maximum() > 0
        bar.setValue(max(1, bar.maximum() // 2))
        qapp.processEvents()
        with_edge = _frame(editor, qapp)
        original = editor._paint_scroll_edge
        editor._paint_scroll_edge = lambda: None
        without_edge = _frame(editor, qapp)
        editor._paint_scroll_edge = original
        assert with_edge != without_edge
        # The fade is confined to the viewport edges; the middle stays crisp.
        mid_row = without_edge.height() // 2
        for x in (40, 140, 320):
            assert with_edge.pixelColor(x, mid_row) == without_edge.pixelColor(x, mid_row)
    finally:
        editor.close()


def test_top_of_file_has_no_top_fade_but_still_fades_the_bottom(qapp) -> None:
    editor = _build_editor(qapp)
    try:
        bar = editor.verticalScrollBar()
        bar.setValue(0)
        qapp.processEvents()
        with_edge = _frame(editor, qapp)
        original = editor._paint_scroll_edge
        editor._paint_scroll_edge = lambda: None
        without_edge = _frame(editor, qapp)
        editor._paint_scroll_edge = original
        assert with_edge != without_edge
        top_rows_same = all(
            with_edge.pixelColor(x, y) == without_edge.pixelColor(x, y)
            for y in range(0, 14)
            for x in range(0, with_edge.width(), 24)
        )
        assert top_rows_same
    finally:
        editor.close()


def test_short_document_skips_the_scroll_edge(qapp) -> None:
    editor = CodeEditorWidget()
    editor.setPlainText("only = 1 line")
    editor.resize(400, 300)
    editor.show()
    qapp.processEvents()
    try:
        bar = editor.verticalScrollBar()
        assert bar.maximum() == 0
        with_edge = _frame(editor, qapp)
        original = editor._paint_scroll_edge
        editor._paint_scroll_edge = lambda: None
        without_edge = _frame(editor, qapp)
        editor._paint_scroll_edge = original
        assert with_edge == without_edge
    finally:
        editor.close()
