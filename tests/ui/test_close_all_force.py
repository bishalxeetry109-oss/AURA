"""close_all(force=True) closes dirty tabs without prompting."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets import editor_tabs as editor_tabs_module
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.editor_tabs import EditorTabs


def _dirty_tabs(tmp_path: Path) -> tuple[EditorTabs, CodeEditor]:
    source = tmp_path / "demo.py"
    source.write_text("x = 1\n", encoding="utf-8")
    tabs = EditorTabs()
    editor = CodeEditor(str(source), engine="native")
    tabs.addTab(editor, "demo.py")
    editor.editor.setPlainText("x = 2\n")
    assert editor.is_dirty()
    return tabs, editor


def test_force_closes_dirty_tabs_without_prompt(qapp, tmp_path: Path, monkeypatch) -> None:
    asked: list[int] = []
    monkeypatch.setattr(
        editor_tabs_module.QMessageBox,
        "question",
        lambda *args, **kwargs: asked.append(1)
        or editor_tabs_module.QMessageBox.StandardButton.Cancel,
    )
    tabs, _editor = _dirty_tabs(tmp_path)
    assert tabs.close_all(force=True) is True
    assert tabs.count() == 0
    assert asked == []


def test_non_force_prompts_and_discards(qapp, tmp_path: Path, monkeypatch) -> None:
    asked: list[int] = []
    monkeypatch.setattr(
        editor_tabs_module.QMessageBox,
        "question",
        lambda *args, **kwargs: asked.append(1)
        or editor_tabs_module.QMessageBox.StandardButton.Discard,
    )
    tabs, _editor = _dirty_tabs(tmp_path)
    assert tabs.close_all(force=False) is True
    assert tabs.count() == 0
    assert asked == [1]
