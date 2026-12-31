"""Aurora Motion pass: live ambient canvas, 3D welcome hero, reduced-motion guards."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.motion import motion_allowed
from aura.ui.qt import QColor, QImage, QPainter, QRect, Qt
from aura.ui.theme.chat_qss import ambient_spec
from aura.ui.theme.palettes import AURORA, PALETTES, THEMES
from aura.ui.theme.tokens import build_qss, resolve_theme, tokens_for
from aura.ui.widgets.ambient_backdrop import _glow_sprite, paint_ambient
from aura.ui.widgets.welcome_hero import AuroraOrb, GlassCard, GradientTitle, WelcomeHero


def test_aurora_theme_is_registered_everywhere() -> None:
    assert "aurora" in THEMES and PALETTES["aurora"] is AURORA
    assert resolve_theme("aurora") == "aurora"
    assert tokens_for("aurora")["aurora"] == AURORA["aurora"]
    qss = build_qss("aurora")
    assert "Aurora Glass" in qss
    assert qss.count("{") == qss.count("}")
    assert AURORA["bg"] in qss


def test_palette_for_tokens_tracks_dark_and_light(qapp) -> None:
    from aura.ui.qt import QPalette
    from aura.ui.theme.tokens import palette_for_tokens

    dark = palette_for_tokens(tokens_for("aurora"))
    light = palette_for_tokens(tokens_for("light"))
    assert dark.color(QPalette.ColorRole.Window).lightness() < 64
    assert light.color(QPalette.ColorRole.Window).lightness() > 200
    assert dark.color(QPalette.ColorRole.WindowText) != light.color(QPalette.ColorRole.WindowText)


def test_live_ambient_layer_paints_with_phase(qapp) -> None:
    spec = ambient_spec("aurora")
    assert len(spec["glows"]) >= 5 and spec.get("aurora")
    assert not _glow_sprite("#7c6cff").isNull()
    image = QImage(160, 100, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert paint_ambient(painter, QRect(0, 0, 160, 100), "aurora", phase=3.5) is True
    painter.end()
    assert image.pixelColor(80, 50) != QColor(0, 0, 0)
    # Phase inside the shooting-star window also paints cleanly.
    meteor = QImage(160, 100, QImage.Format.Format_ARGB32)
    meteor.fill(Qt.GlobalColor.black)
    painter = QPainter(meteor)
    assert paint_ambient(painter, QRect(0, 0, 160, 100), "aurora", phase=0.5) is True
    painter.end()
    assert not meteor.isNull()


def test_motion_allowed_respects_config_and_env(monkeypatch) -> None:
    class _Cfg:
        reduce_motion = False

    class _Svc:
        config = _Cfg()

    assert motion_allowed(_Svc()) is True
    _Svc.config.reduce_motion = True
    assert motion_allowed(_Svc()) is False
    _Svc.config.reduce_motion = False
    monkeypatch.setenv("AURA_REDUCED_MOTION", "1")
    assert motion_allowed(_Svc()) is False


def test_welcome_hero_cards_emit_signals(qapp) -> None:
    hero = WelcomeHero(tokens_for("aurora"))
    assert hero.objectName() == "welcomeOverlay"
    assert isinstance(hero.orb, AuroraOrb)
    assert isinstance(hero.title, GradientTitle)
    assert len(hero.cards) == 6
    assert all(isinstance(card, GlassCard) for card in hero.cards)
    fired: list[str] = []
    hero.new_file_requested.connect(lambda: fired.append("new"))
    hero.terminal_requested.connect(lambda: fired.append("terminal"))
    hero.agent_requested.connect(lambda: fired.append("agent"))
    hero.cards[0].clicked.emit()
    hero.cards[4].clicked.emit()
    hero.cards[5].clicked.emit()
    assert fired == ["new", "terminal", "agent"]


def test_hero_respects_ambient_background_toggle(qapp) -> None:
    hero = WelcomeHero(tokens_for("aurora"))
    hero.resize(600, 480)
    hero.set_ambient_enabled(False)
    hero.show()
    qapp.processEvents()
    assert hero._ambient_enabled is False
    assert not hero._wash_timer.isActive()
    assert not hero.grab().isNull()
    hero.set_ambient_enabled(True)
    assert hero._ambient_enabled is True
    assert hero._wash_timer.isActive()
    hero.close()


def test_hero_parallax_and_floating_shards(qapp) -> None:
    hero = WelcomeHero(tokens_for("aurora"))
    hero.resize(820, 620)
    hero._parallax_target = (0.6, -0.4)
    hero._tick_wash()
    px, py = hero.orb._parallax
    assert px != 0.0 and py != 0.0
    assert hero.title._px != 0.0
    hero.show()
    qapp.processEvents()
    assert not hero.grab().isNull()
    hero.set_animated(False)
    assert hero.orb._parallax == (0.0, 0.0)
    hero.close()


def test_main_window_runs_live_aurora_and_respects_reduce_motion(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    assert win._motion_ok is True
    assert win._aurora_timer.isActive()
    assert win.editor_tabs._welcome.isVisible()
    win.set_theme("aurora")
    qapp.processEvents()
    assert hasattr(win, "_theme_fade")
    app_state.config_service.config.reduce_motion = True
    win._apply_theme()
    qapp.processEvents()
    assert not win._aurora_timer.isActive()
    assert win.editor_tabs._welcome.orb._animated is False
    win.editor_tabs.close_all(force=True)
    win.close()
