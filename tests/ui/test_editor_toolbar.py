"""Stage UI-03: editor toolbar and close-tabs-to-the-right."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.widgets.editor_tabs import EditorTabs


def test_toolbar_buttons_expose_real_actions(qapp) -> None:
    from aura.ui.widgets.editor_toolbar import EditorToolbar

    calls: list[str] = []
    bar = EditorToolbar()
    bar.add_button("find", "search", "Find", lambda: calls.append("find"))
    bar.add_separator()
    bar.add_button("split", "split", "Split", lambda: calls.append("split"))
    assert bar.button("find") is not None
    assert bar.button("split").toolTip() == "Split"
    bar.button("find").click()
    bar.button("split").click()
    assert calls == ["find", "split"]


def test_close_to_right_keeps_left_tabs(qapp, tmp_path: Path) -> None:
    tabs = EditorTabs()
    paths = []
    for name in ("a.py", "b.py", "c.py"):
        p = tmp_path / name
        p.write_text(f"print('{name}')\n", encoding="utf-8")
        paths.append(p)
        tabs.open_file(str(p))
    assert tabs.count() == 3
    tabs.close_to_right(0)
    assert tabs.count() == 1
    assert tabs.current_editor().path == str(paths[0])


def test_close_to_left_keeps_right_tabs(qapp, tmp_path: Path) -> None:
    tabs = EditorTabs()
    paths = []
    for name in ("a.py", "b.py", "c.py"):
        p = tmp_path / name
        p.write_text(f"print('{name}')\n", encoding="utf-8")
        paths.append(p)
        tabs.open_file(str(p))
    assert tabs.count() == 3
    tabs.close_to_left(2)
    assert tabs.count() == 1
    assert tabs.current_editor().path == str(paths[2])


def test_main_window_has_editor_toolbar(qapp, tmp_path: Path) -> None:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    win.show()
    qapp.processEvents()
    for key in ("find", "goto_line", "goto_symbol", "split", "copy_path", "reveal", "word_wrap", "minimap"):
        assert win.editor_toolbar.button(key) is not None, key
    assert win.editor_toolbar.parent() is win.editor_split_container
    win.close()
