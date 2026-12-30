"""Foreground atmosphere: near-camera bokeh over the shell chrome."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QColor, QImage, QPainter, QRect, QRectF, Qt
from aura.ui.theme.materials import (
    DEFAULT_FOREGROUND,
    FOREGROUND_MATERIALS,
    foreground_for,
)
from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import tokens_for
from aura.ui.widgets.foreground_atmosphere import (
    _SHAFTS,
    ForegroundAtmosphere,
    clear_foreground_cache,
    paint_foreground_atmosphere,
)


def _luma(image: QImage) -> int:
    return sum(
        image.pixelColor(x, y).red()
        for y in range(0, image.height(), 3)
        for x in range(0, image.width(), 3)
    )


def _frame(
    theme: str = "aurora",
    seconds: float = 1.2,
    size: tuple[int, int] = (420, 260),
    parallax: tuple[float, float] = (0.0, 0.0),
    intensity: float = 1.0,
    working: bool = False,
    energy: float = 1.0,
) -> QImage:
    image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert (
        paint_foreground_atmosphere(
            painter,
            QRect(0, 0, size[0], size[1]),
            theme,
            seconds,
            tokens_for(theme),
            parallax,
            intensity,
            working,
            1.0,
            energy,
        )
        is True
    )
    painter.end()
    return image


def _lit_pixels(image: QImage) -> int:
    return sum(
        1
        for y in range(0, image.height(), 3)
        for x in range(0, image.width(), 3)
        if image.pixelColor(x, y) != QColor(0, 0, 0)
    )


def test_foreground_paints_light_over_black(qapp) -> None:
    clear_foreground_cache()
    image = _frame()
    assert _lit_pixels(image) > 40


def test_foreground_drifts_over_time(qapp) -> None:
    assert _frame(seconds=0.3) != _frame(seconds=4.2)


def test_foreground_shifts_with_pointer_parallax(qapp) -> None:
    centered = _frame(seconds=2.0)
    shifted = _frame(seconds=2.0, parallax=(0.9, -0.8))
    assert centered != shifted


def test_foreground_quiets_with_intensity(qapp) -> None:
    full = _frame(seconds=1.4, intensity=1.0)
    quiet = _frame(seconds=1.4, intensity=0.25)
    assert _lit_pixels(full) > _lit_pixels(quiet)


def test_foreground_skips_tiny_or_zero_intensity(qapp) -> None:
    image = QImage(80, 60, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert paint_foreground_atmosphere(painter, QRect(0, 0, 80, 60), "aurora", 1.0) is False
    assert paint_foreground_atmosphere(painter, QRect(0, 0, 420, 260), "aurora", 1.0, intensity=0.0) is False
    painter.end()


def test_foreground_renders_for_every_palette(qapp) -> None:
    for theme in PALETTES:
        assert _lit_pixels(_frame(theme=theme)) > 0


def test_foreground_is_dimmer_on_light_themes(qapp) -> None:
    dark = _frame(theme="aurora", seconds=1.0)
    light = _frame(theme="light", seconds=1.0)
    assert _lit_pixels(dark) >= _lit_pixels(light)


def test_foreground_material_packs_are_theme_authored() -> None:
    assert foreground_for("not-a-theme") == DEFAULT_FOREGROUND
    assert foreground_for(None) == DEFAULT_FOREGROUND
    for theme in PALETTES:
        assert theme in FOREGROUND_MATERIALS
        pack = foreground_for(theme)
        assert set(pack) == set(DEFAULT_FOREGROUND)
        assert all(value > 0 for value in pack.values())
    assert foreground_for("cyber")["glint_rate"] > foreground_for("cursor")["glint_rate"]
    assert foreground_for("cyber")["mote_alpha"] > foreground_for("cursor")["mote_alpha"]
    assert foreground_for("cyber")["shaft_alpha"] > foreground_for("cursor")["shaft_alpha"]
    assert foreground_for("cyber")["shaft_angle"] > foreground_for("cursor")["shaft_angle"]


def test_foreground_paints_light_shafts(qapp) -> None:
    assert len(_SHAFTS) >= 2
    full = _frame(theme="aurora", seconds=2.2, intensity=1.0)
    assert _lit_pixels(full) > 0
    # The shafts lean with the pointer, so a sweep changes the frame.
    assert full != _frame(theme="aurora", seconds=2.2, parallax=(0.9, 0.0))


def test_foreground_working_state_brightens_glints(qapp) -> None:
    idle = _frame(theme="aurora", seconds=2.0)
    busy = _frame(theme="aurora", seconds=2.0, working=True)
    assert idle != busy


def test_widget_theme_fade_replays_and_honours_motion(qapp) -> None:
    from aura.ui.qt import QWidget

    host = QWidget()
    host.resize(300, 200)
    overlay = ForegroundAtmosphere(host, tokens_for("dark"))
    assert overlay.blend() == pytest.approx(1.0)
    overlay.set_tokens(tokens_for("light"))
    overlay.set_theme("light")
    overlay.crossfade_from(tokens_for("dark"), "dark", 200)
    assert overlay.blend() < 1.0
    overlay.set_animated(False)
    assert overlay.blend() == pytest.approx(1.0)
    overlay.close()
    host.close()


def test_foreground_crossfade_blends_old_and_new_packs(qapp) -> None:
    from aura.ui.qt import QWidget

    host = QWidget()
    host.resize(320, 200)
    host.show()
    qapp.processEvents()
    overlay = ForegroundAtmosphere(host, tokens_for("dark"))
    overlay.set_animated(False)
    overlay.set_phase(1.4, (0.0, 0.0), 1.0)
    overlay.show()
    settled = overlay.grab().toImage()
    overlay.set_animated(True)
    overlay.set_tokens(tokens_for("light"))
    overlay.set_theme("light")
    overlay.crossfade_from(tokens_for("dark"), "dark", 400)
    assert overlay.blend() == pytest.approx(0.0)
    overlay._on_fade_value(0.5)
    mid = overlay.grab().toImage()
    assert settled != mid
    overlay.set_animated(False)
    final = overlay.grab().toImage()
    assert mid != final
    overlay.close()
    host.close()


def test_foreground_zen_dims_glints_without_muting_the_room(qapp) -> None:
    from aura.ui.qt import QWidget

    host = QWidget()
    host.resize(360, 220)
    host.show()
    qapp.processEvents()
    overlay = ForegroundAtmosphere(host, tokens_for("dark"))
    overlay.set_animated(False)
    overlay.set_phase(1.4, (0.0, 0.0), 1.0)
    overlay.show()
    qapp.processEvents()
    full = overlay.grab().toImage()
    overlay.set_zen(True)
    assert overlay.is_zen()
    calm = overlay.grab().toImage()
    assert _luma(full) > _luma(calm) > 0
    overlay.set_zen(False)
    assert not overlay.is_zen()
    overlay.close()
    host.close()


def test_main_window_zen_dim_survives_theme_reapply(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    overlay = win.foreground_atmosphere
    assert not overlay.is_zen()
    win._toggle_zen_mode()
    assert overlay.is_zen()
    win._apply_theme()
    assert overlay.is_zen()
    win._toggle_zen_mode()
    assert not overlay.is_zen()
    win.close()


def test_dock_edge_glint_paints_a_soft_bloom(qapp) -> None:
    from aura.ui.widgets.living_chrome import paint_dock_edge_glint

    image = QImage(320, 220, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    accent = QColor("#8b5cf6")
    assert paint_dock_edge_glint(painter, 320, 220, "left", 60.0, accent, 0.0) is False
    assert paint_dock_edge_glint(painter, 320, 220, "left", 60.0, accent, 1.0) is True
    painter.end()
    assert _lit_pixels(image) > 0
    blank = QImage(320, 220, QImage.Format.Format_ARGB32)
    blank.fill(Qt.GlobalColor.black)
    painter = QPainter(blank)
    assert paint_dock_edge_glint(painter, 320, 220, "top", 60.0, accent, 1.0) is True
    painter.end()
    assert _lit_pixels(blank) > 0


def test_panel_tab_hover_carries_the_shaft_bloom(qapp) -> None:
    from aura.ui.widgets.primitives import paint_panel_tab

    def _tab(hover: float) -> QImage:
        image = QImage(200, 30, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        assert paint_panel_tab(painter, QRectF(0, 0, 200, 30), hover, tokens_for("aurora")) is True
        painter.end()
        return image

    assert _tab(0.0) != _tab(1.0)


def test_scroll_thumb_tint_follows_foreground_pack() -> None:
    import re

    from aura.ui.theme.qss.glass import glass_qss
    from aura.ui.theme.tokens import build_qss

    cyber = build_qss("cyber")
    cursor = build_qss("cursor")
    cyber_rule = re.search(r"QScrollBar::handle:vertical:hover\s*\{([^}]*)\}", cyber)
    cursor_rule = re.search(r"QScrollBar::handle:vertical:hover\s*\{([^}]*)\}", cursor)
    assert cyber_rule is not None and cursor_rule is not None
    assert cyber_rule.group(1) != cursor_rule.group(1)
    # The lighter pack gives a stronger hover gradient than the quieter one.
    cursor_glass = glass_qss("cursor", tokens_for("cursor"))
    assert "qlineargradient" in cursor_glass


def test_command_capsule_hover_carries_shaft_shimmer(qapp) -> None:
    from aura.ui.widgets.command_capsule import CommandCapsule

    cap = CommandCapsule(tokens=tokens_for("aurora"))
    cap.resize(280, 26)
    cap.set_animated(False)
    cap.set_phase(1.0)

    def _snap(hovered: bool) -> QImage:
        cap.set_hovered(hovered)
        image = QImage(cap.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        cap.render(image)
        return image

    assert _snap(False) != _snap(True)
    cap.close()


def test_scroll_thumb_pulses_on_keypress(qapp) -> None:
    import time

    from aura.ui.qt import QApplication, QEvent, QKeyEvent, QPlainTextEdit
    from aura.ui.widgets.scroll_focus import (
        PULSE_PROPERTY,
        install_scroll_pulse_filter,
        pulse_scroll_thumbs,
    )

    editor = QPlainTextEdit()
    editor.resize(300, 200)
    editor.show()
    qapp.processEvents()
    install_scroll_pulse_filter()
    QApplication.sendEvent(
        editor,
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier, "a"),
    )
    assert editor.verticalScrollBar().property(PULSE_PROPERTY) is True
    bars = pulse_scroll_thumbs(editor, 60)
    assert editor.verticalScrollBar() in bars
    time.sleep(0.12)
    qapp.processEvents()
    assert editor.verticalScrollBar().property(PULSE_PROPERTY) is False
    editor.close()


def test_foreground_energy_speeds_the_glint_cadence(qapp) -> None:
    subtle = _frame(seconds=2.0, energy=0.55)
    cinematic = _frame(seconds=2.0, energy=1.35)
    assert subtle != cinematic
    assert _lit_pixels(cinematic) > 0


def test_widget_depth_scale_roundtrip(qapp) -> None:
    from aura.ui.qt import QWidget

    host = QWidget()
    host.resize(300, 200)
    overlay = ForegroundAtmosphere(host, tokens_for("dark"))
    assert overlay.depth_scale() == pytest.approx(1.0)
    overlay.set_depth_scale(1.35)
    assert overlay.depth_scale() == pytest.approx(1.35)
    overlay.set_depth_scale(99.0)
    assert overlay.depth_scale() == pytest.approx(2.0)
    overlay.close()
    host.close()


def test_scroll_pulse_ignores_key_auto_repeat(qapp) -> None:
    from aura.ui.qt import QApplication, QEvent, QKeyEvent, QPlainTextEdit
    from aura.ui.widgets.scroll_focus import (
        PULSE_PROPERTY,
        install_scroll_pulse_filter,
    )

    editor = QPlainTextEdit()
    editor.resize(300, 200)
    editor.show()
    qapp.processEvents()
    install_scroll_pulse_filter()
    QApplication.sendEvent(
        editor,
        QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_A,
            Qt.KeyboardModifier.NoModifier,
            "a",
            True,
        ),
    )
    assert not editor.verticalScrollBar().property(PULSE_PROPERTY)
    editor.close()


def test_main_window_depth_level_feeds_foreground_energy(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    try:
        win._set_depth_level("cinematic")
        assert win.foreground_atmosphere.depth_scale() == pytest.approx(1.35)
        win._set_depth_level("subtle")
        assert win.foreground_atmosphere.depth_scale() == pytest.approx(0.55)
    finally:
        win.close()


def test_scroll_thumb_pulses_on_wheel_navigation(qapp) -> None:
    from aura.ui.qt import QApplication, QEvent, QPlainTextEdit
    from aura.ui.widgets.scroll_focus import (
        PULSE_PROPERTY,
        install_scroll_pulse_filter,
    )

    editor = QPlainTextEdit()
    editor.resize(300, 200)
    editor.show()
    qapp.processEvents()
    install_scroll_pulse_filter()
    QApplication.sendEvent(editor, QEvent(QEvent.Type.Wheel))
    assert editor.verticalScrollBar().property(PULSE_PROPERTY) is True
    editor.close()


def test_dock_edge_glint_cadence_follows_theme_pack(qapp) -> None:
    from aura.ui.qt import QWidget
    from aura.ui.widgets.living_chrome import DockRevealWash

    host = QWidget()
    host.resize(300, 200)
    cyber = DockRevealWash(host, "left", tokens_for("cyber"), 280, theme="cyber")
    cursor = DockRevealWash(host, "left", tokens_for("cursor"), 280, theme="cursor")
    try:
        assert cyber.glint_strength() > cursor.glint_strength()
        assert cursor.glint_strength() >= 0.45
    finally:
        cyber.close()
        cursor.close()
        host.close()


def test_capsule_shimmer_follows_theme_glint_rate(qapp) -> None:
    from aura.ui.widgets.command_capsule import CommandCapsule

    cap = CommandCapsule(tokens=tokens_for("aurora"))
    cap.resize(280, 26)
    cap.set_animated(False)
    cap.set_phase(1.0)
    cap.set_hovered(True)

    def _snap(theme: str) -> QImage:
        cap.set_theme(theme)
        image = QImage(cap.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        cap.render(image)
        return image

    assert _snap("cyber") != _snap("cursor")
    cap.set_theme("cyber")
    cyber = cap.shimmer_strength()
    cap.set_theme("cursor")
    cursor = cap.shimmer_strength()
    assert cyber > cursor
    cap.close()


def test_section_header_paints_a_hover_sheen(qapp) -> None:
    from aura.ui.widgets.primitives import SectionHeader

    header = SectionHeader("Explorer")
    header.resize(220, 30)
    header.ensurePolished()

    def _snap(sheen: float) -> QImage:
        header._sheen = sheen
        image = QImage(header.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        header.render(image)
        return image

    assert header.sheen_level() == pytest.approx(0.0)
    assert _snap(0.0) != _snap(0.5)
    header.close()


def test_dock_edge_glint_follows_depth_level(qapp) -> None:
    from aura.ui.qt import QWidget
    from aura.ui.widgets.living_chrome import DockRevealWash

    host = QWidget()
    host.resize(300, 200)
    subtle = DockRevealWash(host, "left", tokens_for("aurora"), 280, theme="aurora", depth_scale=0.55)
    cinematic = DockRevealWash(host, "left", tokens_for("aurora"), 280, theme="aurora", depth_scale=1.35)
    try:
        assert cinematic.glint_strength() > subtle.glint_strength()
    finally:
        subtle.close()
        cinematic.close()
        host.close()


def test_status_chip_label_paints_a_hover_sheen(qapp) -> None:
    from aura.ui.widgets.main_window_status import _StatusChipLabel

    chip = _StatusChipLabel("0 tok")
    chip.resize(96, 22)
    chip.ensurePolished()
    assert chip.testAttribute(Qt.WidgetAttribute.WA_Hover) is True

    def _snap(sheen: float) -> QImage:
        chip._sheen = sheen
        image = QImage(chip.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        chip.render(image)
        return image

    assert _snap(0.0) != _snap(0.5)
    chip.close()


def test_status_chips_have_hover_glass_rules() -> None:
    from aura.ui.theme.tokens import build_qss

    qss = build_qss("aurora")
    assert "QStatusBar QLabel#projectIndicator:hover" in qss
    assert "QStatusBar QLabel#agentIndicator:hover" in qss


def test_depth_tab_bar_hover_carries_a_sheen(qapp) -> None:
    from aura.ui.widgets.editor_tabs import _DepthTabBar

    bar = _DepthTabBar()
    bar.addTab("main.py")
    bar.addTab("utils.py")
    bar.resize(280, 34)
    bar.show()
    qapp.processEvents()
    assert bar.sheen_level() == pytest.approx(0.0)

    def _snap(sheen: float) -> QImage:
        bar._hover_index = 1
        bar._sheen = sheen
        image = QImage(bar.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        bar.render(image)
        return image

    assert _snap(0.0) != _snap(0.5)
    bar.close()


def test_tab_sheen_cadence_follows_theme_glint_rate(qapp) -> None:
    from aura.ui.widgets.editor_tabs import _DepthTabBar

    bar = _DepthTabBar()
    bar.set_theme_name("cyber")
    bar._start_hover_sheen()
    cyber = bar._sheen_anim.duration()
    bar.set_theme_name("cursor")
    bar._start_hover_sheen()
    cursor = bar._sheen_anim.duration()
    assert cyber < cursor
    bar.close()


def test_panel_tab_bar_hover_carries_a_sheen(qapp) -> None:
    from aura.ui.widgets.panel_tab_bar import PanelTabBar

    bar = PanelTabBar()
    bar.addTab("Problems")
    bar.addTab("Output")
    bar.resize(280, 34)
    bar.show()
    qapp.processEvents()
    assert bar.sheen_level() == pytest.approx(0.0)

    def _snap(sheen: float) -> QImage:
        bar._hover_index = 1
        bar._sheen = sheen
        image = QImage(bar.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        bar.render(image)
        return image

    assert _snap(0.0) != _snap(0.5)
    bar.close()


def test_editor_toolbar_button_carries_a_hover_sheen(qapp) -> None:
    from aura.ui.widgets.editor_toolbar import EditorToolbar

    bar = EditorToolbar()
    bar.resize(500, 34)
    btn = bar.add_button("run", "play", "Run", lambda: None)
    bar.show()
    qapp.processEvents()

    def _snap(sheen: float) -> QImage:
        btn._sheen = sheen
        image = QImage(btn.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        btn.render(image)
        return image

    assert btn.sheen_level() == pytest.approx(0.0)
    assert _snap(0.0) != _snap(0.5)
    bar.close()


def test_sheen_duration_scales_with_depth_level() -> None:
    from aura.ui.widgets.primitives import set_sheen_depth_scale, sheen_duration_for

    try:
        set_sheen_depth_scale(0.55)
        subtle = sheen_duration_for(1.0)
        set_sheen_depth_scale(1.35)
        cinematic = sheen_duration_for(1.0)
        assert cinematic < subtle
        assert sheen_duration_for(1.9) < sheen_duration_for(0.45)
    finally:
        set_sheen_depth_scale(1.0)


def test_sheen_busy_state_speeds_the_sweep() -> None:
    from aura.ui.widgets.primitives import set_sheen_busy, sheen_duration_for

    try:
        set_sheen_busy(False)
        idle = sheen_duration_for(1.0)
        set_sheen_busy(True)
        busy = sheen_duration_for(1.0)
        assert busy < idle
    finally:
        set_sheen_busy(False)


def test_palette_theme_switch_toasts_the_summary(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    try:
        win._switch_theme_from_palette("cyber")
        last = win._notifications[-1]
        assert last["title"] == "Theme switched"
        assert "Cyber theme" in last["body"]
    finally:
        win.close()


def test_cycle_theme_reports_the_summary(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    try:
        win._cycle_theme()
        message = win.statusBar().currentMessage()
        assert "theme — glint" in message
    finally:
        win.close()


def test_depth_preview_renders_the_foreground_layer(qapp, monkeypatch) -> None:
    from aura.ui.widgets import depth_preview as preview_mod

    calls = []

    def _recorder(painter, rect, theme, seconds, tokens=None, *args, **kwargs):
        calls.append((theme, seconds, rect.width(), rect.height()))
        return True

    monkeypatch.setattr(preview_mod, "paint_foreground_atmosphere", _recorder)
    preview = preview_mod.DepthPreview("aurora", 1.0)
    preview.resize(260, 86)
    preview.show()
    qapp.processEvents()
    preview.grab()
    assert calls
    assert calls[0][0] == "aurora"
    preview.close()


def test_theme_summary_reports_sheen_tempo(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    try:
        summary = win._theme_summary("cyber")
        assert "sheen" in summary and "ms" in summary
    finally:
        win.close()


def test_theme_switch_shows_a_summary_line(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    try:
        win.set_theme("cyber")
        message = win.statusBar().currentMessage()
        assert "Cyber theme" in message
        assert "glint 1.90" in message
        win._show_theme_summary()
        assert "Cyber theme" in win.statusBar().currentMessage()
    finally:
        win.close()


def test_main_window_theme_switch_replays_foreground_fade(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    try:
        win.set_theme("light")
        assert win.foreground_atmosphere.blend() < 1.0
    finally:
        win.close()


def test_widget_working_toggle(qapp) -> None:
    from aura.ui.qt import QWidget

    host = QWidget()
    host.resize(300, 200)
    overlay = ForegroundAtmosphere(host, tokens_for("dark"))
    assert overlay.is_working() is False
    overlay.set_working(True)
    assert overlay.is_working() is True
    overlay.set_working(False)
    assert overlay.is_working() is False
    overlay.close()
    host.close()


def test_scroll_focus_helper_tags_the_focused_area(qapp) -> None:
    from aura.ui.qt import QLabel, QScrollArea, QWidget
    from aura.ui.widgets.scroll_focus import FOCUS_PROPERTY, sync_scroll_focus

    host = QWidget()
    area = QScrollArea(host)
    area.setWidget(QLabel("content"))
    bars = sync_scroll_focus([], area)
    assert area.verticalScrollBar() in bars
    assert area.verticalScrollBar().property(FOCUS_PROPERTY) is True
    assert area.horizontalScrollBar().property(FOCUS_PROPERTY) is True
    bars = sync_scroll_focus(bars, host)
    assert area.verticalScrollBar().property(FOCUS_PROPERTY) is False
    area.close()
    host.close()


def test_main_window_focus_lights_scrollbars(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.qt import QScrollArea
    from aura.ui.widgets.scroll_focus import FOCUS_PROPERTY

    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    try:
        win._on_focus_changed(None, win.explorer)
        ex_scroll = win.explorer.findChild(QScrollArea)
        if ex_scroll is not None:
            assert ex_scroll.verticalScrollBar().property(FOCUS_PROPERTY) is True
        win._on_focus_changed(None, None)
        if ex_scroll is not None:
            assert ex_scroll.verticalScrollBar().property(FOCUS_PROPERTY) is False
    finally:
        win.close()


def test_widget_is_click_through_and_tracks_host(qapp) -> None:
    from aura.ui.qt import QWidget

    host = QWidget()
    host.resize(640, 400)
    overlay = ForegroundAtmosphere(host, tokens_for("aurora"))
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) is True
    assert overlay.geometry() == host.rect()
    host.resize(900, 520)
    overlay.follow_host()
    assert overlay.geometry() == host.rect()
    overlay.close()
    host.close()


def test_widget_freeze_and_toggle(qapp) -> None:
    from aura.ui.qt import QWidget

    host = QWidget()
    host.resize(300, 200)
    overlay = ForegroundAtmosphere(host, tokens_for("dark"))
    overlay.set_phase(3.5, (0.5, -0.4), 1.0)
    assert overlay.phase() == pytest.approx(3.5)
    assert overlay.parallax() == pytest.approx((0.5, -0.4))
    overlay.set_animated(False)
    assert overlay.is_animated() is False
    overlay.set_phase(7.0, (0.9, 0.9), 1.0)
    assert overlay.phase() == 0.0
    assert overlay.parallax() == pytest.approx((0.0, 0.0))
    overlay.set_enabled(False)
    assert overlay.isHidden() is True
    overlay.set_enabled(True)
    assert overlay.isHidden() is False
    overlay.close()
    host.close()


def test_main_window_mounts_foreground_layer(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    overlay = getattr(win, "foreground_atmosphere", None)
    assert isinstance(overlay, ForegroundAtmosphere)
    assert overlay.geometry() == win.rect()
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) is True
    win.resize(1360, 840)
    qapp.processEvents()
    assert overlay.geometry() == win.rect()
    win.close()


def test_main_window_theme_feeds_foreground_layer(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    overlay = win.foreground_atmosphere
    win.set_theme("light")
    qapp.processEvents()
    assert overlay._theme == "light"
    assert overlay._tokens.get("bg") == tokens_for("light")["bg"]
    win.close()
