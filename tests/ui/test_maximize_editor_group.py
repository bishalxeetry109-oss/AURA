"""Maximize / restore the active editor group."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_maximize_editor_group_round_trip(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    first.write_text("print(1)\n", encoding="utf-8")
    second.write_text("print(2)\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.editor_tabs.open_file(str(first))
    qapp.processEvents()

    # One visible group: toggling is a no-op and leaves the action unchecked.
    win._toggle_maximize_editor_group()
    qapp.processEvents()
    assert win._editor_group_maximized is None
    assert not win._maximize_group_action.isChecked()

    # Split and open the second file in group B.
    win._open_in_split_group(str(second))
    qapp.processEvents()
    assert win.editor_tabs_b.isVisible()
    assert win.editor_tabs.isVisible()

    win._toggle_maximize_editor_group()
    qapp.processEvents()
    assert win._editor_group_maximized is not None
    visible = [g for g in win._editor_groups() if g.isVisible()]
    assert len(visible) == 1
    assert win._editor_group_maximized is visible[0]
    assert win._maximize_group_action.isChecked()

    win._toggle_maximize_editor_group()
    qapp.processEvents()
    assert win._editor_group_maximized is None
    assert win.editor_tabs.isVisible() and win.editor_tabs_b.isVisible()
    assert not win._maximize_group_action.isChecked()

    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
