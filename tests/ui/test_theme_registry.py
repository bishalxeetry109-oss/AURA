"""Every concrete theme must be wired into every registry and surface."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.chat_qss import AMBIENT, ambient_spec
from aura.ui.theme.materials import (
    DEPTH_MATERIALS,
    FOREGROUND_MATERIALS,
    MOTION_MATERIALS,
    VOLUMETRIC_MATERIALS,
    foreground_for,
    material_for,
    motion_material_for,
    volumetric_for,
)
from aura.ui.theme.palettes import LIGHT_THEMES, PALETTES, THEMES
from aura.ui.theme.tokens import build_qss, resolve_theme, tokens_for
from aura.ui.widgets.theme_picker import _SWATCHES


def test_every_concrete_theme_is_fully_registered() -> None:
    concrete = [key for key in THEMES if key != "system"]
    assert set(concrete) == set(PALETTES)
    assert set(concrete) <= {key for key, _label in _SWATCHES}
    assert LIGHT_THEMES <= set(concrete)

    for theme in concrete:
        assert resolve_theme(theme) == theme
        tokens = tokens_for(theme)
        assert tokens.get("accent") and tokens.get("bg") and tokens.get("text")

        assert theme in DEPTH_MATERIALS
        assert material_for(theme).lattice_color
        assert theme in MOTION_MATERIALS
        assert motion_material_for(theme)["motion_scale"] > 0
        assert theme in VOLUMETRIC_MATERIALS
        assert volumetric_for(theme)["pane_count"] >= 1
        assert theme in FOREGROUND_MATERIALS
        assert foreground_for(theme)["parallax"] > 0
        assert theme in AMBIENT
        assert ambient_spec(theme)["aurora"]

        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        assert tokens["accent"] in qss
