"""Theme-authored material packs: each theme owns its light and motion rhythm."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication, QImage, QPainter, QRect, QRectF, Qt
from aura.ui.theme.materials import (
    DEFAULT_MATERIAL,
    MOTION_MATERIALS,
    material_for,
    motion_material_for,
)
from aura.ui.theme.palettes import PALETTES, THEMES
from aura.ui.theme.tokens import theme_contract
from aura.ui.widgets.living_chrome import paint_beacon, paint_chrome_sweep
from aura.ui.widgets.primitives import paint_panel_tab


def _sweep_frame(phase: float, theme: str = "aurora", material: dict | None = None) -> QImage:
    image = QImage(900, 32, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    paint_chrome_sweep(
        painter, QRect(0, 0, 900, 32), phase, PALETTES[theme], material=material
    )
    painter.end()
    return image


def _beacon_frame(phase: float, state: str, material: dict | None = None) -> QImage:
    image = QImage(36, 36, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    paint_beacon(painter, 36, phase, state, PALETTES["aurora"], material)
    painter.end()
    return image


def test_material_packs_merge_over_defaults() -> None:
    unknown = motion_material_for("not-a-theme")
    assert unknown == DEFAULT_MATERIAL
    assert motion_material_for(None) == DEFAULT_MATERIAL
    pack = motion_material_for("cyber")
    assert set(pack) == set(DEFAULT_MATERIAL)
    assert pack["sweep_period"] < motion_material_for("cursor")["sweep_period"]
    assert pack["specular"] > motion_material_for("cursor")["specular"]
    assert motion_material_for("light")["shadow"] < motion_material_for("dark")["shadow"]
    for theme in ("dark", "aurora", "light", "cyber", "kali", "cursor"):
        assert theme in MOTION_MATERIALS
    assert "materials" in theme_contract()
    assert set(theme_contract()["materials"]) == set(MOTION_MATERIALS)


def test_theme_material_changes_the_painted_sweep(qapp) -> None:
    base = _sweep_frame(1.2, material=motion_material_for("aurora"))
    cyber = _sweep_frame(1.2, theme="cyber", material=motion_material_for("cyber"))
    dark_cyber = _sweep_frame(1.2, material=motion_material_for("cyber"))
    assert base != dark_cyber or cyber != base
    assert dark_cyber != _sweep_frame(1.2, material=motion_material_for("cursor"))
    # A faster theme visits a different point of the sweep at the same phase.
    assert _sweep_frame(1.2) != _sweep_frame(1.2, material=motion_material_for("cyber"))


def test_theme_material_scales_beacon_motion(qapp) -> None:
    assert _beacon_frame(0.4, "working") != _beacon_frame(
        0.4, "working", material=motion_material_for("cyber")
    )
    assert _beacon_frame(0.4, "working", material=motion_material_for("cyber")) != _beacon_frame(
        0.4, "working", material=motion_material_for("cursor")
    )


def test_depth_qss_uses_theme_shadow_and_specular_weight() -> None:
    from aura.ui.theme.qss.depth import depth_qss

    cyber = depth_qss("cyber", PALETTES["cyber"])
    cursor = depth_qss("cursor", PALETTES["cursor"])
    light = depth_qss("light", PALETTES["light"])
    assert "rgba(0, 0, 0, 0.46)" in cyber
    assert "rgba(0, 0, 0, 0.34)" in cursor
    assert "rgba(15, 23, 42, 0.10)" in light
    assert cyber.count("{") == cyber.count("}")


def test_tokens_carry_material_weights_and_starter_tiles_use_them(qapp, app_state) -> None:
    from aura.ui.widgets.starter_tile import StarterTile

    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    try:
        win.state.config_service.config.theme = "cyber"
        win._apply_theme()
        assert win._tokens["shadow_weight"] == material_for("cyber").shadow
        assert win._tokens["specular_weight"] == material_for("cyber").specular
    finally:
        win.close()

    def _render(tile: StarterTile) -> QImage:
        tile.resize(320, 74)
        tile.ensurePolished()
        image = QImage(tile.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        tile.render(image)
        return image

    base = dict(PALETTES["aurora"])
    heavy = dict(base, shadow_weight=0.96, specular_weight=0.96)
    soft = StarterTile("Explain file", "file", base)
    raised = StarterTile("Explain file", "file", heavy)
    assert _render(soft) != _render(raised)
    soft.close()
    raised.close()


def test_palette_material_scales_follow_active_tokens(qapp) -> None:
    from aura.ui.theme.tokens import set_active_palette
    from aura.ui.widgets.command_palette import _material_scales

    try:
        set_active_palette({"bg": "#121316", "shadow_weight": 0.96, "specular_weight": 0.96})
        shadow, specular = _material_scales()
        assert shadow > 1.0
        assert specular > 1.0
        set_active_palette({"bg": "#f6f7f9", "shadow_weight": 0.10, "specular_weight": 0.94})
        soft_shadow, _ = _material_scales()
        assert soft_shadow < 1.0
        set_active_palette(None)
        default_shadow, default_specular = _material_scales()
        assert default_shadow == pytest.approx(1.0)
        assert default_specular == pytest.approx(1.0)
    finally:
        set_active_palette(None)


def _render_widget(widget, qapp: QApplication, size: tuple[int, int] | None = None) -> QImage:
    if size is not None:
        widget.resize(*size)
    widget.ensurePolished()
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    widget.render(image)
    qapp.processEvents()
    return image


def test_hero_and_panel_tabs_scale_with_material_weights(qapp) -> None:
    from aura.ui.widgets.primitives import SectionHeader
    from aura.ui.widgets.welcome_hero import AuroraOrb, GlassCard

    base = dict(PALETTES["aurora"])
    heavy = dict(base, shadow_weight=0.96, specular_weight=0.96)
    light = dict(PALETTES["light"], shadow_weight=0.10, specular_weight=0.94)

    def _orb(tokens: dict) -> QImage:
        orb = AuroraOrb(tokens, diameter=140)
        orb.set_animated(False)
        orb._phase = 1.0
        image = _render_widget(orb, qapp)
        orb.close()
        return image

    assert _orb(base) != _orb(heavy)

    def _card(tokens: dict) -> QImage:
        card = GlassCard("file", "New File", "Start a blank buffer", "Ctrl+N", tokens)
        card._hover = 1.0
        image = _render_widget(card, qapp, (280, 74))
        card.close()
        return image

    assert _card(base) != _card(heavy)
    assert _card(base) != _card(light)

    def _header(tokens: dict) -> QImage:
        image = QImage(280, 30, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        paint_panel_tab(painter, QRectF(0, 0, 280, 30), 1.0, tokens)
        painter.end()
        return image

    assert _header(base) != _header(heavy)
    assert SectionHeader("Checks").label.text() == "CHECKS"


def test_status_dock_shelf_follows_shadow_weight() -> None:
    from aura.ui.theme.qss.depth import depth_qss

    def _dock(theme: str) -> str:
        qss = depth_qss(theme, PALETTES[theme])
        start = qss.index("QStatusBar")
        return qss[start : qss.index("}", start)]

    assert _dock("cyber") != _dock("cursor")
    assert "gradient" in _dock("cyber")
    assert _dock("light") != _dock("dark")


def test_ambient_stage_renders_with_material_specular(qapp) -> None:
    from aura.ui.widgets.ambient_backdrop import paint_ambient

    def _frame(theme: str) -> QImage:
        image = QImage(420, 300, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        assert paint_ambient(painter, QRect(0, 0, 420, 300), theme, phase=1.4)
        painter.end()
        return image

    assert _frame("cyber") != _frame("cursor")


def test_editor_gutter_edge_scales_with_material_weights(qapp) -> None:
    from aura.ui.widgets.code_editor import CodeEditorWidget

    def _gutter(tokens: dict) -> QImage:
        editor = CodeEditorWidget()
        editor.setPlainText("\n".join(f"line_{i} = {i}" for i in range(20)))
        editor.apply_theme(tokens)
        editor.resize(520, 320)
        editor.show()
        qapp.processEvents()
        image = editor._gutter.grab().toImage()
        editor.close()
        return image

    base = dict(PALETTES["aurora"])
    heavy = dict(base, shadow_weight=0.96, specular_weight=0.96)
    assert _gutter(base) != _gutter(heavy)


def test_main_window_hands_theme_materials_to_living_chrome(qapp, app_state) -> None:
    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    try:
        state = win.state.config_service
        state.config.theme = "cyber"
        win._apply_theme()
        assert win.chrome_sweep.material() == motion_material_for("cyber")
        assert win.status_beacon.material() == motion_material_for("cyber")
        state.config.theme = "cursor"
        win._apply_theme()
        assert win.chrome_sweep.material() == motion_material_for("cursor")
        assert win.status_beacon.material() == motion_material_for("cursor")
        assert THEMES
    finally:
        win.close()
