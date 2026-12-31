"""KALI Glass design language: tokens, theme registration and motion config."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.motion import DURATIONS, EASING, easing
from aura.ui.theme.chat_qss import ambient_spec
from aura.ui.theme.palettes import KALI, PALETTES, THEMES
from aura.ui.theme.qss.glass import glass_tokens
from aura.ui.theme.tokens import build_qss, resolve_theme, tokens_for


def test_kali_palette_matches_the_design_tokens() -> None:
    assert KALI["bg"] == "#090b12"
    assert KALI["bg_secondary"] == "#0d111a"
    assert KALI["bg_elevated"] == "#121827"
    assert KALI["sidebar"] == "#0f1420"
    assert KALI["editor_bg"] == "#0b0f18"
    assert KALI["surface"] == "#121827"
    assert KALI["surface_alt"] == "#171e2d"
    assert KALI["surface_raised"] == "#1b2435"
    assert KALI["surface_hover"] == "#202b40"
    assert KALI["surface_active"] == "#28344b"
    assert KALI["accent"] == "#8b7cff"
    assert KALI["accent_soft"] == "#b49aff"
    assert KALI["accent_cyan"] == "#38bdf8"
    assert KALI["accent_teal"] == "#26d9c8"
    assert KALI["success"] == "#35d39a"
    assert KALI["warning"] == "#f6b85b"
    assert KALI["error"] == "#ff647c"
    assert KALI["text"] == "#f1f3fa"
    assert KALI["text_muted"] == "#a0a9bd"
    assert KALI["text_faint"] == "#7b87a0"
    assert KALI["glass_fill"] == "rgba(23, 30, 45, 0.78)"
    assert KALI["glass_elevated"] == "rgba(27, 36, 53, 0.86)"
    assert KALI["glass_stroke"] == "rgba(160, 175, 210, 0.14)"
    assert KALI["aurora"] == ("#8b7cff", "#38bdf8", "#26d9c8")


def test_kali_theme_is_registered_everywhere() -> None:
    assert "kali" in THEMES
    assert PALETTES["kali"] is KALI
    assert resolve_theme("kali") == "kali"
    assert tokens_for("kali") is KALI


def test_kali_stylesheets_build_and_balance() -> None:
    qss = build_qss("kali")
    assert "#090b12" in qss
    assert "#8b7cff" in qss
    assert "Aurora Glass" in qss
    assert qss.count("{") == qss.count("}")
    flat = build_qss("kali", glass=False)
    assert flat.count("{") == flat.count("}")


def test_kali_ambient_and_glass_tokens() -> None:
    spec = ambient_spec("kali")
    assert spec["canvas"] == "#070910"
    assert len(spec["glows"]) >= 5
    assert len(spec["beams"]) >= 2
    assert spec["aurora"] == ("#8b7cff", "#38bdf8", "#26d9c8")
    assert spec["rim"][0].startswith("#")
    tokens = glass_tokens("kali", KALI)
    for key in ("panel_a", "glass_a", "stroke", "popover_a", "recess_hi"):
        assert key in tokens


def test_kali_is_selectable_in_theme_controls(qapp) -> None:
    from aura.ui.widgets.settings_workspace import SettingsWorkspace
    from aura.ui.widgets.theme_picker import ThemePicker

    picker = ThemePicker("kali")
    assert picker.current() == "kali"
    assert picker.swatch("kali") is not None
    assert picker.swatch("kali").is_selected()

    from aura.core.config import AppConfig

    settings = SettingsWorkspace(AppConfig())
    assert settings.theme.findData("kali") >= 0
    settings.theme.setCurrentIndex(settings.theme.findData("kali"))
    assert settings.theme_picker.current() == "kali"


def test_motion_configuration_is_centralized() -> None:
    for key in ("instant", "quick", "panel", "toast", "pulse"):
        assert DURATIONS[key] > 0
    assert set(EASING) == {"enter", "exit", "standard"}
    assert easing("enter") == EASING["enter"]
    assert easing("missing") == EASING["enter"]
