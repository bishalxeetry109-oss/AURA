"""Theme-authored depth materials for the ambient stage and glass chrome.

One source of truth for how each palette builds its 3D room: floor density,
lattice colour, shadow weight and specular strength. Widgets and the final
depth QSS layer read these values instead of branching on theme names.

The motion packs at the bottom of the file give each theme its own rhythm
for the Living Chrome layer: how often the title strip catches the light,
how strong its specular bands are and how fast continuous motion runs.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DepthMaterial:
    lattice_columns: int
    lattice_rows: int
    lattice_opacity: float
    lattice_color: str
    shadow: float
    specular: float


DEPTH_MATERIALS: dict[str, DepthMaterial] = {
    "dark": DepthMaterial(9, 13, 1.00, "#9db6ff", 0.40, 0.88),
    "cursor": DepthMaterial(7, 11, 0.78, "#8f96aa", 0.34, 0.72),
    "cyber": DepthMaterial(11, 15, 1.08, "#00f0ff", 0.46, 0.96),
    "aurora": DepthMaterial(10, 14, 1.00, "#33e1ff", 0.44, 0.92),
    "kali": DepthMaterial(8, 13, 1.00, "#26d9c8", 0.42, 0.88),
    "nord": DepthMaterial(9, 12, 0.94, "#88c0d0", 0.36, 0.82),
    "obsidian": DepthMaterial(8, 13, 0.96, "#e5b567", 0.42, 0.94),
    "light": DepthMaterial(9, 12, 0.86, "#2d3a66", 0.10, 0.94),
    "solar": DepthMaterial(9, 12, 0.84, "#b98a4a", 0.12, 0.92),
    "sakura": DepthMaterial(9, 12, 0.85, "#d98aa4", 0.11, 0.93),
}


def material_for(theme: str | None) -> DepthMaterial:
    """Return the depth material for a theme, falling back to the dark pack."""
    return DEPTH_MATERIALS.get(str(theme or ""), DEPTH_MATERIALS["dark"])


DEFAULT_MATERIAL: dict[str, float] = {
    "sweep_period": 11.0,  # seconds between specular passes on the title strip
    "sweep_share": 0.36,  # fraction of the period the band is on screen
    "hairline_period": 7.5,  # seconds for one travelling edge highlight
    "specular": 1.0,  # multiplier on specular band and hairline strength
    "shadow": 1.0,  # multiplier on elevation/shadow weight
    "motion_scale": 1.0,  # multiplier on continuous motion speed
}

MOTION_MATERIALS: dict[str, dict[str, float]] = {
    "dark": {
        "sweep_period": 11.0,
        "sweep_share": 0.36,
        "hairline_period": 7.5,
        "specular": 1.0,
        "shadow": 1.0,
        "motion_scale": 1.0,
    },
    "aurora": {
        "sweep_period": 10.0,
        "sweep_share": 0.40,
        "hairline_period": 7.0,
        "specular": 1.15,
        "shadow": 1.10,
        "motion_scale": 1.05,
    },
    "light": {
        "sweep_period": 12.5,
        "sweep_share": 0.34,
        "hairline_period": 8.5,
        "specular": 0.90,
        "shadow": 0.55,
        "motion_scale": 0.95,
    },
    "solar": {
        "sweep_period": 13.5,
        "sweep_share": 0.32,
        "hairline_period": 9.0,
        "specular": 0.88,
        "shadow": 0.58,
        "motion_scale": 0.92,
    },
    "sakura": {
        "sweep_period": 13.0,
        "sweep_share": 0.33,
        "hairline_period": 8.8,
        "specular": 0.90,
        "shadow": 0.56,
        "motion_scale": 0.93,
    },
    "cyber": {
        "sweep_period": 6.5,
        "sweep_share": 0.45,
        "hairline_period": 4.5,
        "specular": 1.45,
        "shadow": 1.25,
        "motion_scale": 1.35,
    },
    "kali": {
        "sweep_period": 9.5,
        "sweep_share": 0.38,
        "hairline_period": 6.5,
        "specular": 1.20,
        "shadow": 1.05,
        "motion_scale": 1.10,
    },
    "cursor": {
        "sweep_period": 15.0,
        "sweep_share": 0.24,
        "hairline_period": 10.0,
        "specular": 0.70,
        "shadow": 0.80,
        "motion_scale": 0.85,
    },
    "nord": {
        "sweep_period": 13.0,
        "sweep_share": 0.30,
        "hairline_period": 8.5,
        "specular": 0.85,
        "shadow": 0.88,
        "motion_scale": 0.92,
    },
    "obsidian": {
        "sweep_period": 12.0,
        "sweep_share": 0.34,
        "hairline_period": 8.0,
        "specular": 1.05,
        "shadow": 1.02,
        "motion_scale": 0.94,
    },
}


def motion_material_for(theme: str | None) -> dict[str, float]:
    """Return the motion/material pack for a theme, merged over the defaults."""
    material = dict(MOTION_MATERIALS["dark"])
    override = MOTION_MATERIALS.get(str(theme or "").lower())
    if override:
        material.update(override)
    return material


DEFAULT_VOLUMETRIC: dict[str, float] = {
    "pane_alpha": 1.0,  # multiplier on glass pane opacity
    "pane_speed": 1.0,  # multiplier on pane drift / rotation speed
    "pane_count": 7.0,  # how many panes to paint (nearest first)
}

VOLUMETRIC_MATERIALS: dict[str, dict[str, float]] = {
    "dark": {"pane_alpha": 1.00, "pane_speed": 1.00, "pane_count": 7},
    "cursor": {"pane_alpha": 0.72, "pane_speed": 0.80, "pane_count": 5},
    "cyber": {"pane_alpha": 1.20, "pane_speed": 1.35, "pane_count": 7},
    "aurora": {"pane_alpha": 1.15, "pane_speed": 1.05, "pane_count": 7},
    "kali": {"pane_alpha": 1.00, "pane_speed": 1.10, "pane_count": 6},
    "nord": {"pane_alpha": 0.86, "pane_speed": 0.90, "pane_count": 6},
    "obsidian": {"pane_alpha": 0.95, "pane_speed": 0.92, "pane_count": 6},
    "light": {"pane_alpha": 0.86, "pane_speed": 0.85, "pane_count": 6},
    "solar": {"pane_alpha": 0.86, "pane_speed": 0.90, "pane_count": 5},
    "sakura": {"pane_alpha": 0.86, "pane_speed": 0.88, "pane_count": 5},
}


def volumetric_for(theme: str | None) -> dict[str, float]:
    """Return the volumetric pane pack for a theme, merged over the defaults."""
    material = dict(DEFAULT_VOLUMETRIC)
    override = VOLUMETRIC_MATERIALS.get(str(theme or "").lower())
    if override:
        material.update(override)
    return material


DEFAULT_FOREGROUND: dict[str, float] = {
    "mote_alpha": 1.0,  # multiplier on the near-camera bokeh strength
    "glint_rate": 1.0,  # multiplier on glint twinkle + drift cadence
    "shaft_alpha": 1.0,  # multiplier on foreground light shafts
    "shaft_angle": 1.0,  # multiplier on shaft angle + pointer lean
    "parallax": 1.0,  # multiplier on the foreground parallax travel
}

FOREGROUND_MATERIALS: dict[str, dict[str, float]] = {
    "dark": {"mote_alpha": 1.00, "glint_rate": 1.00, "shaft_alpha": 1.00, "shaft_angle": 1.00, "parallax": 1.00},
    "aurora": {"mote_alpha": 1.10, "glint_rate": 1.05, "shaft_alpha": 1.10, "shaft_angle": 1.05, "parallax": 1.05},
    "cyber": {"mote_alpha": 1.20, "glint_rate": 1.90, "shaft_alpha": 1.35, "shaft_angle": 1.30, "parallax": 1.15},
    "kali": {"mote_alpha": 1.05, "glint_rate": 1.10, "shaft_alpha": 1.05, "shaft_angle": 1.05, "parallax": 1.05},
    "obsidian": {"mote_alpha": 0.95, "glint_rate": 0.80, "shaft_alpha": 0.95, "shaft_angle": 0.95, "parallax": 0.95},
    "nord": {"mote_alpha": 0.85, "glint_rate": 0.75, "shaft_alpha": 0.80, "shaft_angle": 0.90, "parallax": 0.90},
    "cursor": {"mote_alpha": 0.70, "glint_rate": 0.45, "shaft_alpha": 0.65, "shaft_angle": 0.70, "parallax": 0.85},
    "light": {"mote_alpha": 0.90, "glint_rate": 0.85, "shaft_alpha": 0.85, "shaft_angle": 0.85, "parallax": 0.92},
    "solar": {"mote_alpha": 0.88, "glint_rate": 0.80, "shaft_alpha": 0.82, "shaft_angle": 0.85, "parallax": 0.90},
    "sakura": {"mote_alpha": 0.90, "glint_rate": 0.85, "shaft_alpha": 0.84, "shaft_angle": 0.86, "parallax": 0.90},
}


def foreground_for(theme: str | None) -> dict[str, float]:
    """Return the foreground atmosphere pack for a theme, merged over defaults."""
    material = dict(DEFAULT_FOREGROUND)
    override = FOREGROUND_MATERIALS.get(str(theme or "").lower())
    if override:
        material.update(override)
    return material


# Compatibility names used by living-chrome and the theme contract.
MATERIALS = MOTION_MATERIALS
materials_for = motion_material_for
