import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt, QTextCursor
from aura.ui.widgets.code_editor import CodeEditor


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_find_options_affect_match_count(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("Cat cat concatenate\nCAT\n")
    editor.find_edit.setText("cat")
    assert editor.match_label.text() == "4 matches"
    editor.find_case_button.setChecked(True)
    assert editor.match_label.text() == "2 matches"
    editor.find_word_button.setChecked(True)
    assert editor.match_label.text() == "1 match"
    editor.find_case_button.setChecked(False)
    assert editor.match_label.text() == "3 matches"
    editor.find_word_button.setChecked(False)
    editor.find_regex_button.setChecked(True)
    editor.find_edit.setText(r"c\w+")
    assert "matches" in editor.match_label.text() or "match" in editor.match_label.text()
    editor.close()


def test_find_in_selection_limits_match_count_and_replace(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("cat one cat\ntwo cat cat\n")
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(11, QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)
    editor.find_selection_button.setChecked(True)
    editor.find_edit.setText("cat")
    assert editor.match_label.text() == "2 matches"
    editor.replace_edit.setText("dog")
    editor.replace_all()
    assert editor.text() == "dog one dog\ntwo cat cat\n"
    editor.find_selection_button.setChecked(False)
    assert editor.match_label.text() == "2 matches"
    editor.close()


def test_find_in_selection_next_match_stays_in_bounds(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("one two one\none two\n")
    cursor = editor.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(7, QTextCursor.MoveMode.KeepAnchor)
    editor.editor.setTextCursor(cursor)
    editor.find_selection_button.setChecked(True)
    editor.find_edit.setText("one")
    editor.find_next()
    selected = editor.editor.textCursor().selectedText()
    assert selected == "one"
    assert editor.editor.textCursor().selectionEnd() <= 7
    editor.find_next()
    assert editor.editor.textCursor().selectionEnd() <= 7
    editor.close()


def test_f3_and_shift_f3_step_through_matches(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("one two one")
    editor.find_edit.setText("one")
    editor.editor.keyPressEvent(
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F3, Qt.KeyboardModifier.NoModifier)
    )
    assert editor.editor.textCursor().selectedText() == "one"
    assert editor.editor.textCursor().selectionStart() == 0
    editor.editor.keyPressEvent(
        QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_F3,
            Qt.KeyboardModifier.ShiftModifier,
        )
    )
    assert editor.editor.textCursor().selectedText() == "one"
    editor.close()


def test_select_all_find_matches_creates_multi_cursor(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("cat dog cat cat")
    editor.find_edit.setText("cat")
    assert editor.select_all_find_matches() == 3
    assert editor.editor.textCursor().selectedText() == "cat"
    assert len(editor.editor._extra_ranges) == 2
    editor.close()


def test_alt_enter_in_find_field_selects_all_matches(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("cat dog cat cat")
    editor.find_edit.setText("cat")
    event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Return,
        Qt.KeyboardModifier.AltModifier,
        chr(13),
    )
    assert editor.eventFilter(editor.find_edit, event) is True
    assert editor.editor.textCursor().selectedText() == "cat"
    assert len(editor.editor._extra_ranges) == 2
    editor.close()


def test_find_invalid_regex_and_replace_options(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("alpha beta\nGamma ALPHA\n")
    editor.find_regex_button.setChecked(True)
    editor.find_edit.setText("(")
    assert editor.match_label.text() == "Invalid pattern"
    editor.find_edit.setText(r"alpha")
    editor.find_case_button.setChecked(True)
    editor.replace_edit.setText("delta")
    editor.replace_all()
    assert editor.text() == "delta beta\nGamma ALPHA\n"
    assert editor.match_label.text() == "0 matches"
    editor.close()


def test_find_escape_closes_and_shift_enter_goes_back(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("cat cat\n")
    editor.toggle_find()
    editor.find_edit.setText("cat")
    assert not editor.find_bar.isHidden()
    escape = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert editor.eventFilter(editor.find_edit, escape) is True
    assert editor.find_bar.isHidden() is True
    editor.toggle_find()
    editor.find_edit.setText("cat")
    editor.find_next()
    shift_enter = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Return,
        Qt.KeyboardModifier.ShiftModifier,
    )
    assert editor.eventFilter(editor.find_edit, shift_enter) is True
    editor.close()
