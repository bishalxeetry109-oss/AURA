"""Ctrl+Tab MRU editor switcher."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import Qt
from aura.ui.widgets.editor_switcher import EditorSwitcher


def _entries() -> list[dict]:
    return [
        {"label": "a.py", "detail": "src", "path": "", "group": "Group 1", "group_index": 0, "tab_index": 0},
        {"label": "b.py", "detail": "tests", "path": "", "group": "Group 1", "group_index": 0, "tab_index": 1},
        {"label": "c.py", "detail": "src", "path": "", "group": "Group 2", "group_index": 1, "tab_index": 0},
    ]


def test_switcher_cycles_and_commits_choice(qapp) -> None:
    switcher = EditorSwitcher(_entries(), active_index=1)
    chosen: list[dict] = []
    switcher.chosen.connect(chosen.append)
    assert switcher.current_entry()["label"] == "b.py"
    switcher.step(1)
    assert switcher.current_entry()["label"] == "c.py"
    switcher.step(-1)
    switcher.step(-1)
    assert switcher.current_entry()["label"] == "a.py"
    # Wraps around both ways.
    switcher.step(-1)
    assert switcher.current_entry()["label"] == "c.py"
    switcher._commit()
    assert chosen and chosen[0]["label"] == "c.py"
    switcher.close()


def test_switcher_mounts_shared_pointer_light(qapp) -> None:
    from aura.ui.widgets.living_chrome import ChromePointerLight

    switcher = EditorSwitcher(_entries(), active_index=0)
    switcher.show()
    qapp.processEvents()
    light = switcher.surface.findChild(ChromePointerLight)
    assert light is not None
    assert light.isVisible()
    assert light.geometry() == switcher.surface.rect()
    switcher.close()


def test_switcher_selected_row_carries_the_glass_slab(qapp) -> None:
    switcher = EditorSwitcher(_entries(), active_index=0)
    switcher.show()
    qapp.processEvents()
    first = switcher.list.itemWidget(switcher.list.item(0))
    second = switcher.list.itemWidget(switcher.list.item(1))
    assert first.is_selected()
    assert not second.is_selected()
    switcher.step(1)
    qapp.processEvents()
    assert second.is_selected()
    assert second.is_sheening()
    assert not first.is_selected()
    switcher.close()


def test_switcher_escape_cancels_without_choice(qapp) -> None:
    switcher = EditorSwitcher(_entries(), active_index=0)
    chosen: list[dict] = []
    switcher.chosen.connect(chosen.append)
    switcher.keyPressEvent(_key_event(Qt.Key.Key_Escape))
    assert chosen == []
    switcher.close()


def test_main_window_ctrl_tab_opens_and_switches_editors(qapp, app_state, tmp_path: Path) -> None:
    from aura.ui.main_window import MainWindow

    first = tmp_path / "one.py"
    second = tmp_path / "two.py"
    first.write_text("print(1)\n", encoding="utf-8")
    second.write_text("print(2)\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.editor_tabs.open_file(str(first))
    win.editor_tabs.open_file(str(second))
    qapp.processEvents()
    assert win.editor_tabs.count() >= 2

    win._show_editor_switcher()
    qapp.processEvents()
    switcher = win._editor_switcher
    assert switcher is not None and switcher.isVisible()
    labels = [entry["label"] for entry in switcher._entries]
    assert "one.py" in labels and "two.py" in labels
    # Step to the other entry and activate it.
    current = switcher.current_entry()
    other = next(e for e in switcher._entries if e["label"] != current["label"])
    win._activate_switcher_entry(other)
    qapp.processEvents()
    active = win.editor_tabs.current_editor()
    assert active is not None and active.path.endswith(other["label"])
    switcher.close()
    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()


def _key_event(key):
    from aura.ui.qt import QEvent, QKeyEvent

    return QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
