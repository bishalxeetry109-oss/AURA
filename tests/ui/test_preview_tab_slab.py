"""Preview tabs read as provisional extruded slabs on the editor tab strip."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.tokens import set_active_palette, tokens_for
from aura.ui.widgets.editor_tabs import EditorTabs, _DepthTabBar


def _tab_bar(qapp) -> _DepthTabBar:
    bar = _DepthTabBar()
    bar.addTab("main.py")
    bar.addTab("notes.py")
    bar.setCurrentIndex(0)
    bar.resize(360, 36)
    bar.show()
    qapp.processEvents()
    return bar


def test_tab_bar_tracks_preview_indices(qapp) -> None:
    bar = _tab_bar(qapp)
    try:
        assert bar.preview_indices() == set()
        bar.set_preview_indices([1])
        assert bar.preview_indices() == {1}
        bar.set_preview_indices([-2, 0])
        assert bar.preview_indices() == {0}
    finally:
        bar.close()


def test_preview_tab_paints_a_distinct_slab(qapp) -> None:
    set_active_palette(tokens_for("aurora"))
    bar = _tab_bar(qapp)
    try:
        bar.set_motion_enabled(False)
        plain = bar.grab().toImage()
        bar.set_preview_indices([1])
        qapp.processEvents()
        preview = bar.grab().toImage()
        assert preview != plain
    finally:
        bar.close()


def test_active_preview_tab_is_a_lifted_provisional_card(qapp) -> None:
    set_active_palette(tokens_for("aurora"))
    bar = _tab_bar(qapp)
    try:
        bar.set_motion_enabled(False)
        bar.setCurrentIndex(1)
        active_plain = bar.grab().toImage()
        bar.set_preview_indices([1])
        qapp.processEvents()
        active_preview = bar.grab().toImage()
        assert active_preview != active_plain
    finally:
        bar.close()


def test_editor_tabs_mirrors_preview_tab_and_clears_on_promote(
    qapp, tmp_path: Path
) -> None:
    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("x = 1\n", encoding="utf-8")
    second.write_text("y = 2\n", encoding="utf-8")
    tabs = EditorTabs()
    try:
        tabs.open_file(str(first), preview=True)
        bar = tabs.tabBar()
        assert isinstance(bar, _DepthTabBar)
        first_index = tabs.indexOf(tabs.editor_for_path(str(first)))
        assert bar.preview_indices() == {first_index}

        tabs.open_file(str(second), preview=True)
        second_index = tabs.indexOf(tabs.editor_for_path(str(second)))
        assert bar.preview_indices() == {second_index}

        tabs.promote_preview(tabs.editor_for_path(str(second)))
        assert bar.preview_indices() == set()
    finally:
        tabs.close()
