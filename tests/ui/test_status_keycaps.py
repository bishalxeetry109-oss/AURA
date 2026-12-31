"""Status-bar controls behave as keycaps: hover lifts, press sinks."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.tokens import build_qss


def _block(qss: str, selector: str) -> str:
    return qss.split(selector, 1)[1].split("}", 1)[0]


def test_status_buttons_lift_into_a_lit_keycap_on_hover() -> None:
    qss = build_qss("aurora")
    block = _block(qss, "QStatusBar QToolButton:hover {")
    assert "border-top-color" in block
    assert "stop:0 rgba(255, 255, 255, 0.125)" in block


def test_status_buttons_sink_while_pressed() -> None:
    qss = build_qss("aurora")
    block = _block(qss, "QStatusBar QToolButton:pressed {")
    assert "padding-top: 2px" in block
    assert "stop:0 rgba(0, 0, 0, 0.32)" in block
    assert "border-top-color" in block


def test_status_keycaps_keep_balanced_braces_in_every_theme() -> None:
    for theme in ("aurora", "light", "solar", "sakura", "obsidian"):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        assert "QStatusBar QToolButton:pressed {" in qss


def test_notification_button_shares_the_status_hover_light() -> None:
    qss = build_qss("aurora")
    block = _block(qss, "QStatusBar QToolButton#notificationButton:hover {")
    assert "border: 1px solid rgba(139, 123, 255, 0.45)" in block
    assert "border-top-color" in block
