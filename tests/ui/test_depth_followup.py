"""Depth follow-up pass: breathing focus rim, tile tilt and volumetric packs."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import Qt
from aura.ui.theme.materials import DEPTH_MATERIALS, volumetric_for
from aura.ui.theme.tokens import tokens_for
from aura.ui.widgets.editor_tabs import EditorTabs, _DepthRim
from aura.ui.widgets.premium_pages import AuroraEmblem, DepthButton, GradientTextLabel
from aura.ui.widgets.project_explorer import ProjectExplorer
from aura.ui.widgets.starter_tile import StarterTile


def test_volumetric_materials_cover_every_theme() -> None:
    for theme in DEPTH_MATERIALS:
        pack = volumetric_for(theme)
        assert pack["pane_count"] >= 1
        assert pack["pane_alpha"] > 0.0
        assert pack["pane_speed"] > 0.0
    assert volumetric_for("unknown")["pane_count"] == 7
    assert volumetric_for("light")["pane_alpha"] < volumetric_for("aurora")["pane_alpha"]
    assert volumetric_for("cursor")["pane_count"] < volumetric_for("dark")["pane_count"]


def test_depth_rim_breathes_then_hides(qapp) -> None:
    rim = _DepthRim()
    rim.resize(360, 220)
    rim.set_active_breath(True)
    assert not rim.isHidden()
    rim._tick()
    assert rim._level > 0.0
    assert rim._timer.isActive()
    rim.set_active_breath(False)
    assert rim._timer.isActive() is False
    assert rim._level == 0.0
    assert rim.isHidden()
    rim.close()


def test_breathing_rim_sweeps_light_around_edge(qapp) -> None:
    rim = _DepthRim()
    rim.resize(320, 200)
    rim.set_active_breath(True)
    rim._phase = 0.0
    rim._apply_level()
    qapp.processEvents()
    first = rim.grab().toImage()
    rim._phase = 2.2
    rim._apply_level()
    qapp.processEvents()
    second = rim.grab().toImage()
    assert not first.isNull() and first != second
    rim.set_active_breath(False)
    rim.close()


def test_editor_group_breath_respects_motion(qapp) -> None:
    tabs = EditorTabs()
    tabs.set_motion_enabled(False)
    tabs.set_active_focus(True)
    assert tabs._depth_rim._breath is False
    tabs.set_motion_enabled(True)
    assert tabs._depth_rim._breath is True
    tabs.set_active_focus(False)
    assert tabs._depth_rim._breath is False
    assert tabs._depth_rim.isHidden()
    tabs.close()


def test_starter_tile_tilts_under_pointer(qapp) -> None:
    tile = StarterTile("Explain file", "file", tokens_for("aurora"))
    tile.resize(248, 62)
    tile.show()
    qapp.processEvents()
    idle = tile.grab().toImage()
    tile._hover = 1.0
    tile._tilt = (1.0, -1.0)
    tile.update()
    qapp.processEvents()
    tilted = tile.grab().toImage()
    assert idle != tilted
    tile.set_animated(False)
    assert tile._tilt == (0.0, 0.0)
    tile.close()


def test_explorer_empty_state_uses_3d_emblem_and_gradient_title(qapp) -> None:
    explorer = ProjectExplorer()
    explorer.resize(260, 420)
    explorer.show()
    qapp.processEvents()
    assert isinstance(explorer.empty_emblem, AuroraEmblem)
    assert explorer.empty_emblem.objectName() == "explorerEmptyEmblem"
    title = explorer.findChild(GradientTextLabel, "explorerEmptyTitle")
    assert title is not None
    assert title.text() == "No project open"
    explorer.set_motion_enabled(False)
    assert explorer.empty_emblem._animated is False
    assert not explorer.grab().toImage().isNull()
    explorer.close()


def test_gradient_title_shimmer_animates(qapp) -> None:
    label = GradientTextLabel("What can I help you build?", tokens_for("aurora"), pixel_size=17)
    label.setWordWrap(True)
    label.resize(260, 70)
    label.set_animated(True)
    label.show()
    qapp.processEvents()
    assert label._shimmer_timer.isActive()
    label._phase = 0.0
    label.update()
    qapp.processEvents()
    calm = label.grab().toImage()
    label._phase = 1.6
    label.update()
    qapp.processEvents()
    assert label.grab().toImage() != calm
    label.set_animated(False)
    assert label._shimmer_timer.isActive() is False
    label.close()


def test_depth_button_primary_pulse_animates(qapp) -> None:
    button = DepthButton("Open Project…", variant="primary", tokens=tokens_for("aurora"))
    button.set_pulse(True)
    button.resize(button.sizeHint())
    button.show()
    qapp.processEvents()
    assert button._pulse_timer.isActive()
    button._phase = 0.0
    button.update()
    qapp.processEvents()
    calm = button.grab().toImage()
    button._phase = 1.5
    button.update()
    qapp.processEvents()
    assert button.grab().toImage() != calm
    button.set_animated(False)
    assert button._pulse_timer.isActive() is False
    button.close()


def test_depth_scrim_veils_the_room(qapp) -> None:
    from aura.ui.qt import QWidget
    from aura.ui.widgets.depth_scrim import DepthScrim

    host = QWidget()
    host.resize(400, 300)
    scrim = DepthScrim(host)
    scrim.set_animated(False)
    scrim.show_over()
    qapp.processEvents()
    assert not scrim.isHidden()
    image = scrim.grab().toImage()
    assert not image.isNull()
    assert image.pixelColor(2, 2).alpha() > image.pixelColor(200, 120).alpha()
    scrim.close_scrim()
    qapp.processEvents()
    assert scrim.isHidden()
    host.close()


def test_depth_send_orb_pulses_and_lifts(qapp) -> None:
    from aura.ui.widgets.file_icons import ui_icon
    from aura.ui.widgets.send_orb import DepthSendButton

    orb = DepthSendButton(tokens=tokens_for("obsidian"))
    orb.setIcon(ui_icon("send", "#ffffff", size=18))
    orb.show()
    qapp.processEvents()
    assert orb._timer.isActive()
    orb._phase = 0.0
    orb.update()
    qapp.processEvents()
    calm = orb.grab().toImage()
    orb._phase = 1.2
    orb.update()
    qapp.processEvents()
    pulsing = orb.grab().toImage()
    assert not calm.isNull() and calm != pulsing
    orb._hover = 1.0
    orb.update()
    qapp.processEvents()
    assert orb.grab().toImage() != calm
    orb.setEnabled(False)
    assert orb._timer.isActive() is False
    assert not orb.grab().toImage().isNull()
    orb.close()


def test_code_editor_active_line_glow_paints(qapp) -> None:
    from aura.ui.widgets.code_editor import CodeEditor

    editor = CodeEditor(None, engine="native")
    editor.set_text("def greet(name):\n    return f'Hello, {name}!'\n")
    editor.resize(700, 300)
    editor.show()
    qapp.processEvents()
    image = editor.grab().toImage()
    assert not image.isNull()
    editor.close()


def test_minimap_glass_thumb_changes_on_hover(qapp) -> None:
    from aura.ui.widgets.code_editor import CodeEditor

    editor = CodeEditor(None, engine="native")
    editor.set_text("\n".join(f"value_{i} = {i} * 3" for i in range(160)) + "\n")
    editor.resize(800, 420)
    minimap = editor.minimap
    minimap.resize(84, 200)
    minimap._hover = False
    idle = minimap.grab().toImage()
    minimap._hover = True
    hovered = minimap.grab().toImage()
    assert idle != hovered
    minimap.set_markers([(10, 1), (20, 2)])
    assert not minimap.grab().toImage().isNull()
    editor.close()


def test_gradient_label_wraps_narrow_headings(qapp) -> None:
    label = GradientTextLabel(
        "What can I help you build?",
        tokens_for("aurora"),
        pixel_size=17,
        align=Qt.AlignmentFlag.AlignHCenter,
    )
    label.setWordWrap(True)
    assert label.heightForWidth(120) > label.heightForWidth(600)
    label.resize(170, label.heightForWidth(170))
    label.show()
    qapp.processEvents()
    image = label.grab().toImage()
    assert not image.isNull()
    assert image.height() > 34
    label.close()


def test_depth_button_lifts_with_hover_sheen(qapp) -> None:
    button = DepthButton("Open Project…", variant="primary", tokens=tokens_for("aurora"))
    button.resize(button.sizeHint())
    button.show()
    qapp.processEvents()
    idle = button.grab().toImage()
    button._hover = 1.0
    button._sheen = 0.55
    button.update()
    qapp.processEvents()
    hovered = button.grab().toImage()
    assert idle != hovered
    assert button.sizeHint().height() >= 32
    fired: list[bool] = []
    button.clicked.connect(lambda: fired.append(True))
    button.click()
    assert fired == [True]
    button.set_animated(False)
    assert button._hover == 0.0 and button._sheen is None
    secondary = DepthButton("New Project…", variant="secondary", tokens=tokens_for("aurora"))
    secondary.resize(secondary.sizeHint())
    secondary.show()
    qapp.processEvents()
    assert not secondary.grab().toImage().isNull()
    button.close()
    secondary.close()


def test_explorer_ctas_are_depth_buttons(qapp) -> None:
    explorer = ProjectExplorer()
    buttons = list(explorer._empty_buttons)
    assert len(buttons) == 2
    assert all(isinstance(button, DepthButton) for button in buttons)
    explorer.close()


def test_scrollbars_share_the_glass_language() -> None:
    import re

    from aura.ui.theme.tokens import build_qss

    for theme in ("dark", "light", "obsidian"):
        qss = build_qss(theme)
        hover_rules = re.findall(r"QScrollBar::handle:vertical:hover\s*\{([^}]*)\}", qss)
        assert any("qlineargradient" in rule and "border-color" in rule for rule in hover_rules)
        well_rules = re.findall(r"QScrollArea#kali-well-3d QScrollBar::handle:vertical\s*\{([^}]*)\}", qss)
        assert any("qlineargradient" in rule and "border-top-color" in rule for rule in well_rules)


def test_theme_swatch_lifts_and_glows_on_hover(qapp) -> None:
    from aura.ui.widgets.theme_picker import ThemeSwatch

    swatch = ThemeSwatch("aurora", "Aurora")
    swatch.show()
    qapp.processEvents()
    swatch._hover = 0.0
    swatch.update()
    qapp.processEvents()
    rest = swatch.grab().toImage()
    swatch._hover = 1.0
    swatch.update()
    qapp.processEvents()
    assert swatch.grab().toImage() != rest
    swatch.close()
