"""Small colour helpers shared by theme layers."""
from __future__ import annotations


def _rgba(hex_color: str, alpha: float) -> str:
    """Convert a #RRGGBB hex string into a Qt-compatible rgba() string."""
    clean = hex_color.lstrip("#")
    if len(clean) != 6:
        return hex_color
    r = int(clean[0:2], 16)
    g = int(clean[2:4], 16)
    b = int(clean[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"
