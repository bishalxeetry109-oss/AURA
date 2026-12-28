"""Luminous Depth pass: perspective stage, extruded mark and tactile tiles."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QColor, QImage, QPainter, QPushButton, QRect, Qt
from aura.ui.theme.tokens import build_qss, tokens_for
from aura.ui.widgets.ambient_backdrop import clear_ambient_cache, paint_ambient
from aura.ui.widgets.brand_mark import HoloMark
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.git_panel import GitPanel
from aura.ui.widgets.output_panel import OutputPanel
from aura.ui.widgets.problems_panel import ProblemsPanel
from aura.ui.widgets.project_explorer import _paint_depth_gutter
from aura.ui.widgets.search_panel import SearchPanel
from aura.ui.widgets.starter_tile import StarterTile


def _ambient_frame(
    theme: str,
    phase: float,
    size: tuple[int, int] = (520, 360),
    parallax: tuple[float, float] = (0.0, 0.0),
    intensity: float = 1.0,
) -> QImage:
    image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert (
        paint_ambient(
            painter,
            QRect(0, 0, size[0], size[1]),
            theme,
            phase=phase,
            parallax=parallax,
            intensity=intensity,
        )
        is True
    )
    painter.end()
    return image


def test_depth_lattice_animates_across_the_floor(qapp) -> None:
    clear_ambient_cache()
    first = _ambient_frame("aurora", 1.2)
    second = _ambient_frame("aurora", 2.7)
    assert first != second
    floor_pixels = [first.pixelColor(x, 345) for x in range(40, 480, 40)]
    assert any(color != QColor(0, 0, 0) for color in floor_pixels)
    light = _ambient_frame("light", 1.2)
    assert light != first


def test_ambient_parallax_shifts_the_live_stage(qapp) -> None:
    clear_ambient_cache()
    centered = _ambient_frame("aurora", 1.7)
    shifted = _ambient_frame("aurora", 1.7, parallax=(0.9, -0.6))
    assert centered != shifted


def test_zen_intensity_quiets_live_stage(qapp) -> None:
    clear_ambient_cache()
    full = _ambient_frame("aurora", 1.7)
    quiet = _ambient_frame("aurora", 1.7, intensity=0.55)
    assert full != quiet


def test_depth_empty_state_renders(qapp) -> None:
    empty = DepthEmptyState("search", "No results", "Try another query", tokens_for("aurora"))
    empty.resize(300, 160)
    empty.show()
    qapp.processEvents()
    image = empty.grab().toImage()
    assert not image.isNull()
    assert empty.objectName() == "depthEmptyState"
    empty.set_content("No matches", "Adjust filters", "check")
    assert empty.title.text() == "No matches"
    empty.close()


def test_problems_panel_swaps_between_empty_state_and_rows(qapp) -> None:
    panel = ProblemsPanel()
    panel.resize(420, 260)
    panel.show()
    qapp.processEvents()
    assert not panel.empty_state.isHidden()
    assert panel.empty_state.title.text() == "No problems"
    panel.set_problems(
        [
            {
                "path": "sample.py",
                "line": 4,
                "column": 1,
                "severity": 1,
                "message": "Undefined name",
            }
        ]
    )
    qapp.processEvents()
    assert panel.empty_state.isHidden()
    panel.set_problems([])
    qapp.processEvents()
    assert not panel.empty_state.isHidden()
    panel.close()


def test_search_panel_swaps_between_empty_state_and_results(qapp) -> None:
    panel = SearchPanel()
    panel.resize(420, 320)
    panel.show()
    qapp.processEvents()
    assert not panel.empty_state.isHidden()
    panel._on_finished(0)
    assert not panel.empty_state.isHidden()
    assert panel.empty_state.title.text() == "No results"
    panel._on_finished(2)
    assert panel.empty_state.isHidden()
    panel.close()


def test_output_panel_empty_state_tracks_logs_and_clears(qapp) -> None:
    panel = OutputPanel()
    panel.resize(420, 260)
    panel.show()
    qapp.processEvents()
    assert not panel.empty_state.isHidden()
    assert panel.empty_state.title.text() == "No output yet"
    panel.log("build finished")
    qapp.processEvents()
    assert panel.empty_state.isHidden()
    panel._clear_current()
    qapp.processEvents()
    assert not panel.empty_state.isHidden()
    panel.close()


def test_git_panel_starts_with_depth_empty_state(qapp) -> None:
    panel = GitPanel()
    panel.resize(380, 560)
    panel.show()
    qapp.processEvents()
    assert not panel.empty_state.isHidden()
    assert panel.empty_state.title.text() == "No folder open"
    panel._show_git_empty(
        "Working tree clean",
        "Your changes will appear here when files are modified.",
        "check",
    )
    assert panel.empty_state.title.text() == "Working tree clean"
    panel._hide_git_empty()
    assert panel.empty_state.isHidden()
    panel.close()


def test_theme_lattice_density_differs_between_themes() -> None:
    from aura.ui.theme.materials import DEPTH_MATERIALS, material_for

    cyber = material_for("cyber")
    cursor = material_for("cursor")
    aurora = material_for("aurora")
    assert (cyber.lattice_columns, cyber.lattice_rows) != (
        cursor.lattice_columns,
        cursor.lattice_rows,
    )
    assert aurora.lattice_rows > cursor.lattice_rows
    assert set(DEPTH_MATERIALS) == {
        "dark",
        "cursor",
        "cyber",
        "aurora",
        "kali",
        "nord",
        "obsidian",
        "light",
        "solar",
        "sakura",
    }
    assert material_for("unknown") is DEPTH_MATERIALS["dark"]


def test_cross_group_tab_transfer_replays_the_lift(qapp) -> None:
    from aura.ui.widgets.editor_tabs import EditorTabs

    tabs = EditorTabs()
    bar = tabs.tabBar()
    tabs.replay_tab_lift()
    assert bar._lift_anim.duration() == 230
    assert bar._lift < 1.0
    assert not tabs._depth_rim.isHidden()
    bar._lift_anim.stop()
    tabs._depth_rim._anim.stop()
    tabs.close()


def test_holo_mark_renders_distinct_frames_and_stops_when_disabled(qapp) -> None:
    mark = HoloMark(tokens_for("aurora"), size=68)
    mark.resize(68, 68)
    mark.show()
    qapp.processEvents()
    mark._phase = 0.0
    mark.update()
    qapp.processEvents()
    calm = mark.grab().toImage()
    mark._phase = 0.65
    mark.update()
    qapp.processEvents()
    swept = mark.grab().toImage()
    assert not calm.isNull() and not swept.isNull()
    assert calm != swept
    assert mark._timer.isActive()
    mark.set_animated(False)
    assert not mark._timer.isActive()
    mark.close()


def test_starter_tile_keeps_button_contract_and_paints_hover(qapp) -> None:
    tile = StarterTile("Explain file", "file", tokens_for("aurora"))
    tile.resize(248, 62)
    tile.show()
    qapp.processEvents()
    idle = tile.grab().toImage()
    tile._hover = 1.0
    tile._sheen = 0.55
    tile.update()
    qapp.processEvents()
    hovered = tile.grab().toImage()

    assert isinstance(tile, QPushButton)
    assert tile.objectName() == "starterCard"
    assert tile.text() == "Explain file"
    assert tile.accessibleName() == "Explain file"
    assert idle != hovered
    fired: list[bool] = []
    tile.clicked.connect(lambda: fired.append(True))
    tile.click()
    assert fired == [True]
    tile.close()


def test_holo_mark_and_starter_tiles_are_wired_into_agent_empty_state(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    assert isinstance(win.chat_panel.empty_mark, HoloMark)
    tiles = [w for w in win.chat_panel.findChildren(StarterTile)]
    assert len(tiles) == 6
    assert all(tile.objectName() == "starterCard" for tile in tiles)
    win._toggle_zen_mode()
    assert win._ambient_intensity == 0.55
    win._on_focus_changed(None, win.editor_tabs_b)
    assert win.editor_tabs_b._depth_rim._rest_level == 0.46
    assert win.editor_tabs._focus_scrim._dim == 0.24
    win._toggle_zen_mode()
    assert win._ambient_intensity == 1.0
    assert win.editor_tabs_b._depth_rim._rest_level == 0.0
    win.close()


def test_luminous_depth_qss_is_final_and_balanced_everywhere() -> None:
    for theme in ("dark", "light", "cursor", "cyber", "aurora", "kali"):
        qss = build_qss(theme)
        assert "Luminous Depth" in qss
        assert qss.count("{") == qss.count("}")
        assert qss.index("Luminous Depth") > qss.index("Premium 3D sidebar")
    flat = build_qss("dark", glass=False)
    assert "Luminous Depth" not in flat


def test_explorer_gutter_shades_nested_depth_without_row_geometry(qapp) -> None:
    tokens = tokens_for("aurora")
    image = QImage(180, 48, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    _paint_depth_gutter(painter, QRect(64, 8, 110, 24), 2, 14, tokens)
    painter.end()
    assert image.pixelColor(48, 20).alpha() > 0
    assert image.pixelColor(34, 20).alpha() > 0
    assert image.pixelColor(70, 20).alpha() == 0

    flat = QImage(180, 48, QImage.Format.Format_ARGB32)
    flat.fill(Qt.GlobalColor.transparent)
    painter = QPainter(flat)
    _paint_depth_gutter(painter, QRect(64, 8, 110, 24), 0, 14, tokens)
    painter.end()
    assert flat.pixelColor(48, 20).alpha() == 0
