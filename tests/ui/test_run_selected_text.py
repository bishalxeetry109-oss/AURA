"""Run Selected Text in Terminal (Terminal: Run Selected Text)."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.terminal_panel import TerminalPanel


def test_terminal_panel_run_in_active_executes_and_creates(qapp) -> None:
    panel = TerminalPanel()
    session = panel._active
    assert session is not None
    calls: list[str] = []
    session._execute = calls.append
    assert panel.run_in_active("echo hi") is True
    assert calls == ["echo hi"]
    assert panel.run_in_active("   ") is False
    panel.close()


def test_main_window_runs_selected_text(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.qt import QTextCursor

    source = tmp_path / "script.py"
    source.write_text("print('hello')\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    editor = win.editor_tabs.open_file(str(source))
    qapp.processEvents()
    widget = editor.editor
    cursor = widget.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(len("print('hello')"), QTextCursor.MoveMode.KeepAnchor)
    widget.setTextCursor(cursor)
    sent: list[str] = []
    win.terminal.run_in_active = lambda text: sent.append(text) or True
    win._run_selected_text_in_terminal()
    assert sent == ["print('hello')"]
    assert "Running print('hello')" in win.statusBar().currentMessage()

    sent.clear()
    empty = widget.textCursor()
    empty.clearSelection()
    widget.setTextCursor(empty)
    win._run_selected_text_in_terminal()
    assert sent == []
    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
