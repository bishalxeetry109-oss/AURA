"""Shared color and ambient-gradient helpers for custom-painted widgets."""
from __future__ import annotations

from typing import Any

from aura.ui.qt import QColor

DEFAULT_AURORA: tuple[str, str, str] = ("#4d6bff", "#8b5cf6", "#22d3ee")


def mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def aurora(tokens: dict[str, Any] | None) -> tuple[str, str, str]:
    colors = (tokens or {}).get("aurora")
    if isinstance(colors, (list, tuple)) and len(colors) >= 3:
        return (str(colors[0]), str(colors[1]), str(colors[2]))
    return DEFAULT_AURORA


def is_light(tokens: dict[str, Any] | None) -> bool:
    bg = str((tokens or {}).get("bg") or "#121316")
    color = QColor(bg)
    return color.isValid() and color.lightness() > 128
