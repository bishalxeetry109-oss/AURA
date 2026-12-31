"""Coverage for the Obsidian theme (onyx black — champagne gold accent)."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.chat_qss import ambient_spec
from aura.ui.theme.materials import DEPTH_MATERIALS, material_for, motion_material_for, volumetric_for
from aura.ui.theme.palettes import OBSIDIAN, PALETTES, THEMES
from aura.ui.theme.tokens import build_qss, resolve_theme, tokens_for
from aura.ui.widgets.theme_picker import _SWATCHES


def test_obsidian_theme_is_registered_everywhere() -> None:
    assert "obsidian" in THEMES
    assert PALETTES["obsidian"] is OBSIDIAN
    assert resolve_theme("obsidian") == "obsidian"
    assert tokens_for("obsidian")["accent"] == OBSIDIAN["accent"]
    assert "obsidian" in DEPTH_MATERIALS
    assert material_for("obsidian").lattice_color == OBSIDIAN["accent"]
    assert motion_material_for("obsidian")["motion_scale"] == 0.94
    assert volumetric_for("obsidian")["pane_count"] >= 1
    assert ambient_spec("obsidian")["aurora"] == OBSIDIAN["aurora"]
    assert "obsidian" in {key for key, _label in _SWATCHES}


def test_obsidian_qss_is_balanced_and_tokenful() -> None:
    qss = build_qss("obsidian")
    assert qss.count("{") == qss.count("}")
    assert OBSIDIAN["bg"] in qss
    assert OBSIDIAN["accent"] in qss


def test_obsidian_palette_meets_wcag_aa_for_body_text() -> None:
    def luminance(hex_color: str) -> float:
        value = hex_color.lstrip("#")
        channels = [int(value[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
        linear = [
            c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    def contrast(a: str, b: str) -> float:
        high, low = sorted((luminance(a), luminance(b)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    assert contrast(OBSIDIAN["text"], OBSIDIAN["bg"]) >= 4.5
    assert contrast(OBSIDIAN["text_muted"], OBSIDIAN["surface"]) >= 4.5
