"""WCAG AA contrast guardrail for every palette in the design system."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import PALETTES, THEMES


def _luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    channels = [int(value[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


_TEXT_PAIRS = (
    ("text", "bg"),
    ("text", "surface"),
    ("text_muted", "surface"),
    ("text_muted", "surface_alt"),
    ("text", "surface_hover"),
    ("text", "selection"),
    ("editor_fg", "editor_bg"),
    ("editor_fg", "current_line"),
)


@pytest.mark.parametrize("theme", [name for name in THEMES if name in PALETTES])
def test_body_and_muted_text_clear_wcag_aa(theme: str) -> None:
    palette = PALETTES[theme]
    for foreground, background in _TEXT_PAIRS:
        ratio = _contrast(palette[foreground], palette[background])
        assert ratio >= 4.5, f"{theme}: {foreground} on {background} is {ratio:.2f}"


@pytest.mark.parametrize("theme", [name for name in THEMES if name in PALETTES])
def test_status_and_accent_text_clear_wcag_aa(theme: str) -> None:
    palette = PALETTES[theme]
    for key in ("accent", "success", "warning", "error"):
        ratio = _contrast(palette[key], palette["bg"])
        assert ratio >= 4.5, f"{theme}: {key} on bg is {ratio:.2f}"
