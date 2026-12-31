"""Explorer tree sort order: name / type / modified."""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def _names(explorer) -> list[str]:
    from aura.ui.qt import Qt

    model = explorer.proxy
    root = explorer.tree.rootIndex()
    return [
        str(model.data(model.index(i, 0, root), int(Qt.ItemDataRole.DisplayRole)))
        for i in range(model.rowCount(root))
    ]


def _wait_loaded(qapp, explorer, expected: int) -> None:
    for _ in range(500):
        qapp.processEvents()
        if explorer.proxy.rowCount(explorer.tree.rootIndex()) >= expected:
            return
        time.sleep(0.02)
    qapp.processEvents()


def _wait_names(qapp, explorer, expected: list[str]) -> list[str]:
    names = _names(explorer)
    for _ in range(500):
        if names == expected:
            return names
        qapp.processEvents()
        time.sleep(0.02)
        names = _names(explorer)
    qapp.processEvents()
    return _names(explorer)


def test_explorer_sorts_by_name_type_and_modified(qapp, tmp_path: Path) -> None:
    from aura.ui.widgets.project_explorer import ProjectExplorer

    old, mid, new = tmp_path / "a.md", tmp_path / "c.txt", tmp_path / "b.py"
    old.write_text("old\n", encoding="utf-8")
    mid.write_text("mid\n", encoding="utf-8")
    new.write_text("new\n", encoding="utf-8")
    (tmp_path / "zdir").mkdir()
    os.utime(old, (1_600_000_000, 1_600_000_000))
    os.utime(mid, (1_700_000_000, 1_700_000_000))
    os.utime(new, (1_800_000_000, 1_800_000_000))

    explorer = ProjectExplorer()
    explorer.resize(320, 420)
    explorer.show()
    explorer.set_root(str(tmp_path))
    _wait_loaded(qapp, explorer, 4)

    assert _wait_names(qapp, explorer, ["zdir", "a.md", "b.py", "c.txt"]) == [
        "zdir",
        "a.md",
        "b.py",
        "c.txt",
    ]

    explorer.set_sort_order("type")
    assert _wait_names(qapp, explorer, ["zdir", "a.md", "b.py", "c.txt"]) == [
        "zdir",
        "a.md",
        "b.py",
        "c.txt",
    ]

    explorer.set_sort_order("modified")
    assert _wait_names(qapp, explorer, ["zdir", "b.py", "c.txt", "a.md"]) == [
        "zdir",
        "b.py",
        "c.txt",
        "a.md",
    ]

    seen: list[str] = []
    explorer.sort_order_changed.connect(seen.append)
    explorer.set_sort_order("name", announce=True)
    assert seen == ["name"]
    assert _names(explorer) == ["zdir", "a.md", "b.py", "c.txt"]
    explorer.close()


def test_main_window_persists_explorer_sort_order(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.explorer.set_sort_order("modified", announce=True)
    qapp.processEvents()
    assert app_state.config_service.config.sidebar.sort_order == "modified"
    win.explorer.set_sort_order("name", announce=True)
    qapp.processEvents()
    assert app_state.config_service.config.sidebar.sort_order == "name"
    win.close()
