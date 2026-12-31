"""Stylesheet sanity: the generated QSS only uses properties Qt understands.

Qt silently drops declarations it does not know (``letter-spacing``,
``text-transform``, ``line-height`` and friends are web CSS, not Qt Style
Sheets), so a typo or a copy-pasted CSS rule looks fine in review and does
nothing at runtime. This test fails the build on any unknown property.
"""

from __future__ import annotations

import re

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import build_qss

# Qt Style Sheets Reference — every property a stylesheet rule may declare.
QT_PROPERTIES = frozenset(
    """
    alternate-background-color background background-attachment background-clip
    background-color background-image background-origin background-position
    background-repeat border border-bottom border-bottom-color
    border-bottom-left-radius border-bottom-right-radius border-bottom-style
    border-bottom-width border-color border-image border-left border-left-color
    border-left-style border-left-width border-radius border-right
    border-right-color border-right-style border-right-width border-style
    border-top border-top-color border-top-left-radius border-top-right-radius
    border-top-style border-top-width border-width bottom color font font-family
    font-size font-style font-weight gridline-color height icon-size image left
    margin margin-bottom margin-left margin-right margin-top max-height max-width
    outline outline-color outline-offset outline-radius outline-style
    min-height min-width padding padding-bottom padding-left padding-right
    padding-top placeholder-text-color position right selection-background-color
    selection-color show-decoration-selected spacing subcontrol-origin
    subcontrol-position text-align text-decoration top width
    combobox-popup dialogbuttonbox-buttons-have-icons
    lineedit-password-character messagebox-text-interaction-flags
    """.split()
)

# `stop:` is the colour stop inside qlineargradient(...) rather than a property.
_GRADIENT_STOP = re.compile(r"stop\s*:", re.I)


def _declarations(qss: str) -> set[str]:
    names: set[str] = set()
    for line in qss.splitlines():
        if _GRADIENT_STOP.search(line):
            continue
        match = re.match(r"\s*([a-z][a-z-]*)\s*:", line)
        if match:
            names.add(match.group(1))
    return names


@pytest.mark.parametrize("theme", sorted(PALETTES))
def test_every_stylesheet_property_is_supported_by_qt(theme: str) -> None:
    qss = build_qss(theme)
    unknown = sorted(
        name
        for name in _declarations(qss)
        if name not in QT_PROPERTIES and not name.startswith("qproperty-")
    )
    assert unknown == [], f"{theme} declares properties Qt ignores: {unknown}"
