"""Shell motion polish: animated brand mark, panel reveal, theme swatch picker."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

import time
from pathlib import Path

from aura.core.config import AppConfig
from aura.ui.qt import QColor, QPixmap
from aura.ui.theme.tokens import tokens_for
from aura.ui.widgets.brand_mark import GlowLogo
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.settings_workspace import SettingsWorkspace
from aura.ui.widgets.theme_picker import AccentPicker, ThemePicker
from aura.ui.widgets.welcome_hero import WelcomeHero


def test_glow_logo_keeps_the_label_pixmap_contract(qapp) -> None:
    pixmap = QPixmap(18, 18)
    pixmap.fill(QColor("#6c94f5"))
    logo = GlowLogo(pixmap, tokens_for("aurora"))
    assert logo.objectName() == "menuBrand"
    assert not logo.pixmap().isNull()
    logo.set_animated(False)
    logo.set_tokens(tokens_for("light"))
    logo.show()
    qapp.processEvents()
    logo.close()


def test_theme_picker_emits_and_syncs_hidden_combo(qapp) -> None:
    picker = ThemePicker("dark")
    fired: list[str] = []
    picker.currentChanged.connect(fired.append)
    picker.swatch("aurora").picked.emit("aurora")
    assert fired == ["aurora"]
    assert picker.current() == "aurora"
    assert picker.swatch("aurora").is_selected()

    settings = SettingsWorkspace(AppConfig())
    assert settings.theme_picker.current() == AppConfig().theme
    settings.theme_picker.currentChanged.emit("light")
    settings._on_theme_picked("light")
    assert settings.updated_config().theme == "light"
    settings.theme.setCurrentIndex(settings.theme.findData("aurora"))
    assert settings.theme_picker.current() == "aurora"
    assert settings.updated_config().theme == "aurora"
    settings.close()


def test_accent_picker_syncs_with_hidden_combo(qapp) -> None:
    settings = SettingsWorkspace(AppConfig())
    assert settings.accent_picker.current() == "default"
    fired: list[str] = []
    settings.accent_picker.currentChanged.connect(fired.append)
    settings.accent_picker.swatch("cyan").picked.emit("cyan")
    assert fired == ["cyan"]
    assert settings.accent_picker.current() == "cyan"
    assert settings.updated_config().accent_color == "#22d3ee"
    settings.accent_color.setCurrentIndex(settings.accent_color.findData("#a78bfa"))
    assert settings.accent_picker.current() == "violet"
    assert settings.updated_config().accent_color == "#a78bfa"
    settings.close()


def test_pickers_support_arrow_key_navigation(qapp) -> None:
    picker = ThemePicker("dark")
    fired: list[str] = []
    picker.currentChanged.connect(fired.append)
    picker.swatch("dark").navigate.emit(1)
    assert picker.current() == "light"
    assert fired[-1] == "light"
    picker.swatch("light").navigate.emit(-1)
    assert picker.current() == "dark"
    accents = AccentPicker("default")
    accents.swatch("default").navigate.emit(1)
    assert accents.current() == "indigo"


def test_hero_hides_orb_when_editor_is_narrow_and_short(qapp) -> None:
    hero = WelcomeHero(tokens_for("aurora"))
    hero.setFixedSize(480, 560)
    hero.show()
    for _ in range(50):
        qapp.processEvents()
        if not hero.orb.isVisible():
            break
        time.sleep(0.01)
    assert not hero.orb.isVisible()
    hero.setFixedSize(820, 600)
    for _ in range(50):
        qapp.processEvents()
        if hero.orb.isVisible():
            break
        time.sleep(0.01)
    assert hero.orb.isVisible()
    hero.close()


def test_hero_recent_chips_filter_missing_files_and_emit(qapp, tmp_path: Path) -> None:
    target = tmp_path / "app.py"
    target.write_text("print('hi')\n", encoding="utf-8")
    hero = WelcomeHero(tokens_for("aurora"))
    fired: list[str] = []
    hero.file_requested.connect(fired.append)
    hero.set_recents([str(target), str(tmp_path / "missing.py"), ""])
    assert len(hero._recent_chips) == 1
    assert hero._recent_wrap.isVisibleTo(hero)
    hero._recent_chips[0].clicked.emit(str(target))
    assert fired == [str(target)]
    hero.set_recents([])
    assert not hero._recent_chips
    assert not hero._recent_wrap.isVisibleTo(hero)

    tabs = EditorTabs()
    tabs.set_recent_files([str(target)])
    assert len(tabs._welcome._recent_chips) == 1
    tabs.close()


def test_panel_reveal_animation_runs_and_honours_reduced_motion(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win._toggle_dock_panel()
    qapp.processEvents()
    assert win.terminal_dock.isVisible()
    animation = getattr(win, "_panel_reveal", None)
    assert animation is not None and animation.duration() > 0
    animation.stop()
    win._finish_panel_reveal(win.terminal_dock, win.terminal_dock.setMinimumHeight, 150)
    win._show_panel_tab("Terminal")
    qapp.processEvents()
    win._panel_tabs.setCurrentIndex(0)
    qapp.processEvents()

    win.terminal_dock.setVisible(False)
    win._motion_ok = False
    win._panel_reveal = None
    win._toggle_dock_panel()
    qapp.processEvents()
    assert win.terminal_dock.isVisible()
    assert win._panel_reveal is None
    win._motion_ok = True
    win._toggle_explorer_dock()
    win._toggle_explorer_dock()
    qapp.processEvents()
    assert win.explorer_dock.isVisible()
    dock_anim = getattr(win, "_dock_reveal", None)
    assert dock_anim is not None and dock_anim.duration() > 0
    dock_anim.stop()
    win._release_dock_width(win.explorer_dock, 220)

    win._apply_layout_preset("editor")
    qapp.processEvents()
    assert not win.explorer_dock.isVisible()
    assert not win.chat_dock.isVisible()
    win._apply_layout_preset("default")
    qapp.processEvents()
    assert win.explorer_dock.isVisible() and win.chat_dock.isVisible()
    win.editor_tabs.close_all(force=True)
    win.close()
