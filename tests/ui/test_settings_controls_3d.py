"""Settings controls are styled as recessed 3D wells."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.tokens import build_qss


def test_settings_controls_get_recessed_well_styles() -> None:
    qss = build_qss("aurora")
    for selector in (
        "QFrame#settingsPage QComboBox",
        "QFrame#settingsPage QLineEdit",
        "QFrame#settingsPage QSpinBox",
        "QFrame#settingsPage QDoubleSpinBox",
        "QFrame#settingsPage QComboBox::drop-down",
        "QFrame#settingsPage QComboBox QAbstractItemView",
    ):
        assert selector in qss


def test_settings_controls_style_in_light_and_dark() -> None:
    for theme in ("dark", "light", "obsidian"):
        qss = build_qss(theme)
        block = qss.split("QFrame#settingsPage QComboBox,", 1)[1][:1200]
        assert "qlineargradient" in block


def test_dialogs_share_the_recessed_well_style() -> None:
    qss = build_qss("aurora")
    for selector in (
        "QDialog#modelDialog QComboBox",
        "QDialog#modelDialog QLineEdit",
        "QDialog#modelDialog QSpinBox",
        "QDialog#historyDialog QLineEdit",
    ):
        assert selector in qss


def test_settings_checkbox_indicator_has_lit_top_lip() -> None:
    qss = build_qss("aurora")
    assert "QFrame#settingsPage QCheckBox::indicator:checked" in qss
    indicator = qss.split("QFrame#settingsPage QCheckBox::indicator {", 1)[1][:500]
    assert "qlineargradient" in indicator
