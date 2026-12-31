"""Normalize every stylesheet font-size onto the shared type scale."""
from __future__ import annotations

import re

from aura.ui.theme.metrics import TYPE_PT

_FONT_SIZE_RE = re.compile(r"font-size:\s*([0-9.]+)pt;")


def type_role_pt(size: float) -> float:
    """Map an arbitrary point size to its nearest semantic role."""
    if size <= 8.75:
        return TYPE_PT["caption"]
    if size <= 9.25:
        return TYPE_PT["label"]
    if size <= 10.75:
        return TYPE_PT["body"]
    if size <= 12.5:
        return TYPE_PT["title"]
    if size <= 17.5:
        return TYPE_PT["heading"]
    return TYPE_PT["display"]


def apply_type_scale(qss: str) -> str:
    """Rewrite every font-size declaration to one of the six type roles."""
    def replace(match: re.Match[str]) -> str:
        value = type_role_pt(float(match.group(1)))
        return f"font-size: {value:g}pt;"

    return _FONT_SIZE_RE.sub(replace, qss)
