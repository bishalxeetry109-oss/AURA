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


def test_outline_lists_symbols_and_jumps_to_line(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    target = tmp_path / "sample.py"
    target.write_text(
        "class Foo:\n"
        "    def bar(self):\n"
        "        return 1\n"
        "\n"
        "def baz():\n"
        "    return 2\n",
        encoding="utf-8",
    )
    editor = win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    win._refresh_outline()
    qapp.processEvents()

    kinds = [(kind, name, line) for kind, name, line, _sig in win.outline_view._symbols]
    assert ("class", "Foo", 1) in kinds
    assert ("method", "bar", 2) in kinds
    assert ("function", "baz", 5) in kinds

    item = win.outline_view.list.item(2)
    win.outline_view._on_item_clicked(item)
    assert editor.get_cursor_position()["line"] == 5
    win.close()


def test_notifications_raise_toast_and_update_status_entry(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win.notify("Build finished", "No errors", "success", 5000)
    qapp.processEvents()

    assert len(win._notifications) == 1
    assert win._notifications[0]["title"] == "Build finished"
    assert win.notification_button.text() == "Notifications 1"
    assert win.toasts.isVisible()
    assert len(win.toasts._toasts) == 1

    win._clear_notifications()
    assert win._notifications == []
    assert win.notification_button.text() == "Notifications"
    win.close()


def test_checks_completion_emits_notification(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win._on_checks_finished_notify("pytest -q", 1, 2.4)
    assert win._notifications[-1]["kind"] == "warning"
    win._on_checks_finished_notify("pytest -q", 0, 1.2)
    assert win._notifications[-1]["kind"] == "success"
    assert win._notifications[-1]["title"] == "Checks passed"
    win.close()
