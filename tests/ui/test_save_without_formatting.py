"""Save Without Formatting (Ctrl+K S) skips format-on-save."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_save_without_formatting_skips_formatter(qapp, app_state, tmp_path, monkeypatch) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets.code_editor import CodeEditor

    source = tmp_path / "sample.py"
    source.write_text("x = 1\n", encoding="utf-8")
    calls: list[str] = []
    monkeypatch.setattr(
        CodeEditor, "format_document", lambda self: calls.append(self.path or "") or True
    )

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    editor = win.editor_tabs.open_file(str(source))
    qapp.processEvents()
    win.editor_tabs._format_on_save = True  # noqa: SLF001

    editor.editor.setPlainText("y=2\n")
    assert editor.is_dirty()
    win._save_without_formatting()
    qapp.processEvents()
    assert calls == []
    assert source.read_text(encoding="utf-8") == "y=2\n"
    assert not editor.is_dirty()

    editor.editor.setPlainText("z=3\n")
    win.editor_tabs.save_editor(editor)
    qapp.processEvents()
    assert len(calls) == 1

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
