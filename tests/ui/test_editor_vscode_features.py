from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QTextCursor
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.editor_tabs import EditorTabs

PY_SAMPLE = (
    "def build(items):\n"
    "    total = 0\n"
    "    for item in items:\n"
    "        if item:\n"
    "            total += item\n"
    "    return total\n"
    "\n"
    "class Box:\n"
    "    def __init__(self, value=0):\n"
    "        self.value = value\n"
)


def _editor(qapp, path: Path | None = None) -> CodeEditor:
    editor = CodeEditor(str(path) if path else None, engine="native")
    return editor


def test_word_at_cursor_for_occurrence_highlight(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("total = 1\ntotal += total\n")
    widget = editor.editor
    cursor = widget.textCursor()
    cursor.setPosition(3)
    widget.setTextCursor(cursor)
    assert widget.word_at_cursor() == "total"
    cursor.setPosition(0)
    cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
    widget.setTextCursor(cursor)
    assert widget.word_at_cursor() == ""
    widget.repaint()
    editor.close()


def test_indent_fold_regions_and_toggle(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text(PY_SAMPLE)
    widget = editor.editor
    widget.refresh_folds()
    # Function body, nested loop/if, and class body all fold.
    assert 0 in widget._fold_regions
    assert 2 in widget._fold_regions
    assert 3 in widget._fold_regions
    assert 7 in widget._fold_regions

    assert widget.toggle_fold(0) is True
    hidden = [
        i
        for i in range(widget.document().blockCount())
        if not widget.document().findBlockByNumber(i).isVisible()
    ]
    assert hidden == [1, 2, 3, 4, 5]
    assert widget.folded_ranges() == [(0, 5)]

    assert widget.toggle_fold(0) is True
    assert all(
        widget.document().findBlockByNumber(i).isVisible()
        for i in range(widget.document().blockCount())
    )
    assert widget.toggle_fold(50) is False


def test_selection_transforms_and_sort_lines(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("b = 1\na = 2\n")
    widget = editor.editor
    cursor = widget.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    widget.setTextCursor(cursor)
    assert editor.sort_lines_ascending() is True
    assert widget.toPlainText() == "a = 2\nb = 1\n"
    cursor = widget.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    widget.setTextCursor(cursor)
    assert editor.transform_uppercase() is True
    assert widget.toPlainText() == "A = 2\nB = 1\n"
    cursor = widget.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    widget.setTextCursor(cursor)
    assert editor.transform_lowercase() is True
    assert widget.toPlainText() == "a = 2\nb = 1\n"
    cursor = widget.textCursor()
    cursor.clearSelection()
    widget.setTextCursor(cursor)
    assert editor.transform_uppercase() is False
    editor.close()


def test_fold_all_and_unfold_all(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text(PY_SAMPLE)
    widget = editor.editor
    assert editor.fold_all() >= 3
    assert len(widget.folded_ranges()) >= 3
    editor.unfold_all()
    assert widget.folded_ranges() == []
    editor.close()


def test_fold_moves_cursor_out_of_hidden_region(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text(PY_SAMPLE)
    widget = editor.editor
    widget.refresh_folds()
    cursor = widget.textCursor()
    cursor.setPosition(len("def build(items):\n    total = 0"))
    widget.setTextCursor(cursor)
    widget.toggle_fold(0)
    assert widget.textCursor().blockNumber() == 0
    assert widget.textCursor().block().isVisible()


def test_fold_at_cursor_toggles_enclosing_region(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text(PY_SAMPLE)
    widget = editor.editor
    widget.refresh_folds()
    cursor = widget.textCursor()
    cursor.setPosition(widget.document().findBlockByNumber(1).position())
    widget.setTextCursor(cursor)
    assert widget.fold_at_cursor(True) is True
    assert widget.folded_ranges() == [(0, 5)]
    assert widget.fold_at_cursor(False) is True
    assert widget.folded_ranges() == []


def test_bracket_matching_positions(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("result = call(alpha, (beta + 1))\n")
    widget = editor.editor
    text = widget.toPlainText()
    cursor = widget.textCursor()
    cursor.setPosition(text.index("(alpha") + 1)
    widget.setTextCursor(cursor)
    matches = widget.bracket_match_positions()
    assert len(matches) == 2
    assert text[matches[0]] == "("
    assert text[matches[1]] == ")"

    cursor.setPosition(0)
    widget.setTextCursor(cursor)
    assert widget.bracket_match_positions() == []


def test_minimap_density_fits_dock(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("\n".join(f"line_number_{i} = {i} * 7" for i in range(600)) + "\n")
    editor.resize(800, 400)
    minimap = editor.minimap
    minimap.resize(84, 180)
    pixmap = minimap._render(180)
    assert not pixmap.isNull()
    assert pixmap.width() > 0
    assert pixmap.height() <= 180
    rect = minimap._viewport_rect()
    assert rect.height() >= 6
    assert rect.top() >= 0
    assert rect.bottom() <= 180


def test_rename_symbol_to_replaces_whole_words(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("value = 1\nother = value + value_extra\n")
    count = editor.rename_symbol_to("value", "total")
    assert count == 2
    text = editor.text()
    assert "total = 1" in text
    assert "other = total + value_extra" in text
    assert editor.rename_symbol_to("missing", "x") == 0


def test_format_document_trims_trailing_space_and_blanks(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("a = 1   \n\n\n")
    assert editor.format_document() is True
    assert editor.text() == "a = 1\n"
    assert editor.format_document() is False


def test_sticky_scroll_reports_enclosing_scope(qapp) -> None:
    editor = _editor(qapp)
    body = "\n".join(f"    x{i} = {i}" for i in range(80))
    editor.set_text(f"def outer():\n{body}\n")
    editor.resize(640, 120)
    editor.show()
    qapp.processEvents()
    widget = editor.editor
    widget.refresh_folds()
    widget.verticalScrollBar().setValue(widget.verticalScrollBar().maximum())
    qapp.processEvents()
    assert widget._sticky_header_blocks() == [0]
    widget.set_sticky_scroll(False)
    assert widget._sticky_scroll_enabled is False
    editor.close()


def test_multi_cursor_ctrl_d_replaces_all_occurrences(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("alpha = 1\nalpha = 2\nalpha = 3\n")
    widget = editor.editor
    cursor = widget.textCursor()
    cursor.setPosition(0)
    widget.setTextCursor(cursor)
    assert widget.add_next_occurrence() is True
    assert widget.add_next_occurrence() is True
    assert len(widget.extra_cursor_ranges()) == 2
    widget._apply_multi_edit("insert", "beta")
    assert widget.toPlainText() == "beta = 1\nbeta = 2\nbeta = 3\n"
    widget.clear_extra_cursors()
    assert widget.extra_cursor_ranges() == []


def test_multi_cursor_alt_click_insert_and_backspace(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("abc\ndef\n")
    widget = editor.editor
    cursor = widget.textCursor()
    cursor.setPosition(1)
    widget.setTextCursor(cursor)
    widget.add_cursor_at(5)
    widget._apply_multi_edit("insert", "X")
    assert widget.toPlainText() == "aXbc\ndXef\n"
    widget._apply_multi_edit("backspace")
    assert widget.toPlainText() == "abc\ndef\n"


def test_select_all_occurrences_multi_edit(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("count = 0\nprint(count)\nreturn count\n")
    widget = editor.editor
    cursor = widget.textCursor()
    cursor.setPosition(0)
    widget.setTextCursor(cursor)
    assert widget.select_all_occurrences() == 3
    widget._apply_multi_edit("insert", "total")
    assert widget.toPlainText() == "total = 0\nprint(total)\nreturn total\n"


def test_add_cursor_above_and_below(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("aaa\nbbb\nccc\n")
    widget = editor.editor
    cursor = widget.textCursor()
    cursor.setPosition(1)
    widget.setTextCursor(cursor)
    assert widget.add_cursor_below() is True
    assert widget.add_cursor_below() is True
    assert len(widget.extra_cursor_ranges()) == 2
    widget._apply_multi_edit("insert", "X")
    assert widget.toPlainText() == "aXaa\nbXbb\ncXcc\n"


def test_box_column_cursors_insert_on_each_line(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("aaa\nbbb\nccc\n")
    widget = editor.editor
    widget._set_box_cursors(0, 2, 1)
    assert len(widget.extra_cursor_ranges()) == 2
    widget._apply_multi_edit("insert", "X")
    assert widget.toPlainText() == "aXaa\nbXbb\ncXcc\n"


def test_box_selection_replaces_and_deletes_columns(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("aaXXbb\nccXXdd\neeXXff\n")
    widget = editor.editor
    widget._update_box_range(0, 2, 2, 4)
    assert widget.box_selection_text() == "XX\nXX\nXX"
    widget._box_apply_text("Y")
    assert widget.toPlainText() == "aaYbb\nccYdd\neeYff\n"
    widget._update_box_range(0, 2, 1, 3)
    widget._box_delete(False)
    assert widget.toPlainText() == "aabb\nccdd\neeYff\n"


def test_box_selection_delete_with_zero_width_caret(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("abc\ndef\n")
    widget = editor.editor
    widget._update_box_range(0, 1, 1, 1)
    widget._box_delete(True)
    assert widget.toPlainText() == "bc\nef\n"


def test_rename_in_open_editors_updates_every_tab(qapp) -> None:
    tabs = EditorTabs()
    first = CodeEditor(engine="native")
    first.set_text("x = 1\n")
    second = CodeEditor(engine="native")
    second.set_text("y = x + x\n")
    tabs.addTab(first, "first")
    tabs.addTab(second, "second")
    changed = tabs.rename_in_open_editors("x", "value", exclude=first)
    assert changed == 2
    assert second.text() == "y = value + value\n"
    assert first.text() == "x = 1\n"


def test_json_formatter_indents_document(qapp, tmp_path) -> None:
    source = tmp_path / "data.json"
    editor = CodeEditor(str(source), engine="native")
    editor.set_text('{"a": 1, "b": [1, 2]}')
    assert editor.format_document() is True
    assert editor.text() == '{\n    "a": 1,\n    "b": [\n        1,\n        2\n    ]\n}\n'


def test_editor_exposes_vscode_actions(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text(PY_SAMPLE)
    assert hasattr(editor, "goto_definition")
    assert hasattr(editor, "toggle_line_comment")
    assert hasattr(editor, "duplicate_line")
    assert hasattr(editor.editor, "toggle_fold")
    assert hasattr(editor.editor, "bracket_match_positions")
