"""Editor tab cycling and editor-group focus navigation."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_cycle_editor_tabs_wraps(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    paths = []
    for name in ("one.py", "two.py", "three.py"):
        path = tmp_path / name
        path.write_text(f"print({name!r})\n", encoding="utf-8")
        paths.append(str(path))
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    for path in paths:
        win.editor_tabs.open_file(path)
    qapp.processEvents()
    count = win.editor_tabs.count()
    assert count >= 3
    win.editor_tabs.setCurrentIndex(0)
    win._cycle_editor_tab(1)
    assert win.editor_tabs.currentIndex() == 1
    win._cycle_editor_tab(-1)
    assert win.editor_tabs.currentIndex() == 0
    win._cycle_editor_tab(-1)
    assert win.editor_tabs.currentIndex() == count - 1
    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()


def test_focus_adjacent_editor_group_only_with_splits(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    target = tmp_path / "split.py"
    target.write_text("print('split')\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    # One visible group: the command is a no-op with a status hint.
    win._focus_adjacent_editor_group(1)
    assert "Only one editor group" in win.statusBar().currentMessage()
    win._open_in_split_group(str(target))
    qapp.processEvents()
    visible = [g for g in win._editor_groups() if g.isVisible()]
    assert len(visible) == 2
    win._focus_adjacent_editor_group(1)
    win._focus_adjacent_editor_group(-1)
    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
