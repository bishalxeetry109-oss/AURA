from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_breadcrumb_symbol_dropdown_tracks_cursor_and_jumps(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    target = tmp_path / "symbols_demo.py"
    target.write_text(
        "class Widget:\n"
        "    def render(self):\n"
        "        return 1\n"
        "\n"
        "def helper():\n"
        "    return 2\n",
        encoding="utf-8",
    )
    editor = win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    bar = editor.breadcrumb
    assert bar._symbol_button is not None
    assert bar._symbol_button.objectName() == "breadcrumbSymbol"

    editor.goto_line(2)
    qapp.processEvents()
    assert bar._symbol_button.text() in {"Widget", "render"}

    jumped: list[int] = []
    bar.symbol_activated.connect(jumped.append)
    bar.symbol_activated.emit(5)
    qapp.processEvents()
    assert jumped == [5]
    assert editor.get_cursor_position()["line"] == 5
    assert bar._symbol_button.text() == "helper"

    win.editor_tabs.close_all(force=True)
    win.close()
