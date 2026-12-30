"""Find/Replace: Preserve Case toggle and regex backreferences."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.code_editor import CodeEditor


def _editor(qapp) -> CodeEditor:
    editor = CodeEditor(None, engine="native")
    return editor


def test_preserve_case_replaces_with_matching_case(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("Cat cat CAT Dogs\n")
    editor.find_edit.setText("cat")
    editor.find_preserve_button.setChecked(True)
    editor.replace_edit.setText("dog")
    editor.replace_all()
    assert editor.text() == "Dog dog DOG Dogs\n"

    editor.find_edit.setText("dogs")
    editor.replace_edit.setText("foxes")
    editor.replace_all()
    assert editor.text().endswith("Foxes\n")
    editor.close()


def test_preserve_case_off_uses_literal_replacement(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("Cat cat CAT\n")
    editor.find_edit.setText("cat")
    editor.replace_edit.setText("dog")
    editor.replace_all()
    assert editor.text() == "dog dog dog\n"
    editor.close()


def test_regex_replacement_expands_capture_groups(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("alpha beta\n")
    editor.find_regex_button.setChecked(True)
    editor.find_edit.setText(r"(\w+) (\w+)")
    editor.replace_edit.setText("$2 $1")
    editor.replace_all()
    assert editor.text() == "beta alpha\n"

    editor.set_text("one two\n")
    editor.find_edit.setText(r"(\w+) (\w+)")
    editor.replace_edit.setText(r"\2-\1")
    editor.replace_all()
    assert editor.text() == "two-one\n"
    editor.close()
