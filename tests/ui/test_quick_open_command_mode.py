"""Quick Open `>` mode runs commands from the command palette."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.command_palette import QuickOpenDialog, _PaletteRow


def test_gt_prefix_runs_command(qapp, tmp_path) -> None:
    ran: list[str] = []
    dialog = QuickOpenDialog(
        str(tmp_path),
        recent_files=[],
        command_provider=lambda _q: [
            ("Edit: Format Selection", "Edit", lambda: ran.append("format"))
        ],
    )
    dialog.input.setText(">format")
    qapp.processEvents()
    assert dialog.prefix.text() == ">"
    labels = []
    for row in range(dialog.list.count()):
        widget = dialog.list.itemWidget(dialog.list.item(row))
        if isinstance(widget, _PaletteRow):
            labels.append(widget.label.text())
    assert "Edit: Format Selection" in labels
    dialog._activate_current()
    assert ran == ["format"]

    dialog.input.setText("demo.py")
    qapp.processEvents()
    assert dialog.prefix.text() != ">"
    dialog.reject()


def test_main_window_command_rows(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    rows = win._quick_command_rows("Format Selection")
    assert any(row[0] == "Edit: Format Selection" for row in rows)
    assert win._quick_command_rows("zzzz-not-a-command") == []
    win.close()
