"""Ambient depth level control: subtle, balanced and cinematic."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig


def test_depth_level_defaults_to_balanced() -> None:
    assert AppConfig().depth_level == "balanced"


def test_depth_level_scales_stage_and_menu(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    assert win._depth_scale() == 1.0
    win._set_depth_level("cinematic")
    assert win.state.config_service.config.depth_level == "cinematic"
    assert win._depth_scale() == pytest.approx(1.35)
    cinematic = win._parallax_strength()
    win._set_depth_level("subtle")
    assert win._depth_scale() == pytest.approx(0.55)
    subtle = win._parallax_strength()
    assert cinematic > subtle * 1.5
    checked = [action.data() for action in win._depth_level_group.actions() if action.isChecked()]
    assert checked == ["subtle"]
    win._set_depth_level("unknown")
    assert win._depth_scale() == 1.0
    win._cycle_depth_level()
    assert win.state.config_service.config.depth_level == "cinematic"
    win._cycle_depth_level()
    assert win.state.config_service.config.depth_level == "subtle"
    win.close()


def test_depth_level_scales_hero_stage(qapp) -> None:
    from aura.ui.widgets.welcome_hero import WelcomeHero

    hero = WelcomeHero()
    hero.set_depth_scale(1.35)
    assert hero._depth_scale == pytest.approx(1.35)
    hero.set_depth_scale(9.0)
    assert hero._depth_scale == pytest.approx(1.6)
    hero.set_animated(False)
    hero.resize(600, 400)
    hero.show()
    qapp.processEvents()
    assert not hero.grab().toImage().isNull()
    hero.close()


def test_depth_level_exposed_in_settings(qapp) -> None:
    from aura.ui.widgets.settings_workspace import SettingsWorkspace

    workspace = SettingsWorkspace(AppConfig())
    config = AppConfig()
    config.depth_level = "cinematic"
    workspace.load_config(config)
    assert workspace.depth_level.currentData() == "cinematic"
    workspace.depth_level.setCurrentIndex(workspace.depth_level.findData("subtle"))
    assert workspace.updated_config().depth_level == "subtle"
    workspace.close()


def test_depth_preview_tracks_theme_depth_and_motion(qapp) -> None:
    from aura.ui.widgets.settings_workspace import SettingsWorkspace

    config = AppConfig()
    config.theme = "obsidian"
    config.depth_level = "cinematic"
    workspace = SettingsWorkspace(config)
    workspace.load_config(config)
    preview = workspace.depth_preview
    assert preview._theme == "obsidian"
    assert preview._depth_scale == pytest.approx(1.35)
    workspace.depth_level.setCurrentIndex(workspace.depth_level.findData("subtle"))
    assert preview._depth_scale == pytest.approx(0.55)
    preview.clicked.emit()
    qapp.processEvents()
    assert workspace.depth_level.currentData() == "balanced"
    assert preview._depth_scale == pytest.approx(1.0)
    workspace.reduce_motion.setChecked(True)
    assert preview._animated is False
    preview.resize(300, 86)
    preview.show()
    qapp.processEvents()
    assert not preview.grab().toImage().isNull()
    workspace.close()


def test_depth_preview_cycles_from_keyboard(qapp) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from aura.ui.widgets.depth_preview import DepthPreview

    preview = DepthPreview(theme="aurora", depth_scale=1.0)
    preview.show()
    qapp.processEvents()
    assert preview.focusPolicy() == Qt.FocusPolicy.StrongFocus
    fired: list[bool] = []
    preview.clicked.connect(lambda: fired.append(True))
    QTest.keyClick(preview, Qt.Key.Key_Return)
    QTest.keyClick(preview, Qt.Key.Key_Space)
    assert len(fired) == 2
    preview.close()


def test_theme_hover_previews_the_depth_card(qapp) -> None:
    from aura.ui.widgets.settings_workspace import SettingsWorkspace

    config = AppConfig()
    config.theme = "obsidian"
    workspace = SettingsWorkspace(config)
    workspace.load_config(config)
    preview = workspace.depth_preview
    assert preview._theme == "obsidian"
    workspace.theme_picker.hovered.emit("sakura")
    assert preview._theme == "sakura"
    workspace.theme_picker.hovered.emit("")
    assert preview._theme == "obsidian"
    workspace.close()


def test_theme_focus_previews_the_depth_card(qapp) -> None:
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QFocusEvent

    from aura.ui.widgets.settings_workspace import SettingsWorkspace

    config = AppConfig()
    config.theme = "aurora"
    workspace = SettingsWorkspace(config)
    workspace.load_config(config)
    preview = workspace.depth_preview
    swatch = workspace.theme_picker._swatches["nord"]
    swatch.focusInEvent(QFocusEvent(QEvent.Type.FocusIn))
    assert preview._theme == "nord"
    swatch.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut))
    assert preview._theme == "aurora"
    workspace.close()


def test_accent_hover_previews_the_depth_card(qapp) -> None:
    from aura.ui.widgets.settings_workspace import SettingsWorkspace

    config = AppConfig()
    config.theme = "aurora"
    workspace = SettingsWorkspace(config)
    workspace.load_config(config)
    preview = workspace.depth_preview
    assert preview._accent == ""
    workspace.accent_picker.hovered.emit("emerald")
    assert preview._accent == "#34d399"
    workspace.accent_picker.hovered.emit("")
    assert preview._accent == ""
    workspace.close()
