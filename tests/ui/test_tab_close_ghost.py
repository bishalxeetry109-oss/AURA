"""Closing editor tabs lifts a brief ghost out of the tab strip."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.editor_tabs import EditorTabs, _DepthTabBar, _TabLiftGhost


def test_tab_lift_ghost_paints_and_fades(qapp) -> None:
    bar = _DepthTabBar()
    bar.addTab("main.py")
    bar.addTab("notes.py")
    bar.resize(360, 38)
    bar.show()
    qapp.processEvents()
    try:
        rect = bar.tabRect(1)
        bar.play_tab_close(rect)
        qapp.processEvents()
        ghost = getattr(bar, "_tab_ghost", None)
        assert isinstance(ghost, _TabLiftGhost)
        assert ghost.isVisible()
        ghost._anim.stop()
        ghost._t = 0.0
        ghost.update()
        start = ghost.grab().toImage()
        ghost._t = 0.5
        ghost.update()
        middle = ghost.grab().toImage()
        ghost._t = 1.0
        ghost.update()
        end = ghost.grab().toImage()
        assert not start.isNull()
        assert middle != start
        assert end != middle
        ghost.deleteLater()
    finally:
        bar.close()


def test_closing_a_tab_spawns_the_ghost(qapp, tmp_path: Path) -> None:
    target = tmp_path / "one.py"
    target.write_text("x = 1\n", encoding="utf-8")
    tabs = EditorTabs()
    tabs.resize(700, 400)
    tabs.show()
    qapp.processEvents()
    try:
        tabs.open_file(str(target))
        qapp.processEvents()
        tabs.close_tab(0)
        qapp.processEvents()
        ghosts = tabs.tabBar().findChildren(_TabLiftGhost)
        assert ghosts
        for ghost in ghosts:
            ghost._anim.stop()
            ghost.deleteLater()
    finally:
        tabs.close()


def test_reduced_motion_skips_the_tab_ghost(qapp, tmp_path: Path) -> None:
    target = tmp_path / "two.py"
    target.write_text("y = 2\n", encoding="utf-8")
    tabs = EditorTabs()
    tabs.resize(700, 400)
    tabs.show()
    qapp.processEvents()
    try:
        tabs.set_motion_enabled(False)
        tabs.open_file(str(target))
        qapp.processEvents()
        tabs.close_tab(0)
        qapp.processEvents()
        assert not tabs.tabBar().findChildren(_TabLiftGhost)
    finally:
        tabs.close()
