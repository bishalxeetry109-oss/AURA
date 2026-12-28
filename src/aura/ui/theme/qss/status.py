"""Accessible status-bar control styles."""
from __future__ import annotations

from typing import Any

from aura.ui.theme.metrics import MONO_STACK, TYPE_PT


def _status_button_qss(t: dict[str, Any]) -> str:
    """Style focusable status-bar controls and their keyboard focus ring."""
    caption = TYPE_PT["caption"]
    accent_border = t.get("accent_border", t["accent"])
    return f"""
/* ======================================================
   Accessible status-bar controls
   ====================================================== */
QStatusBar QToolButton#branchIndicator,
QStatusBar QToolButton#privacyIndicator,
QStatusBar QToolButton#problemsIndicator,
QStatusBar QToolButton#indentIndicator,
QStatusBar QToolButton#encodingIndicator,
QStatusBar QToolButton#eolIndicator,
QStatusBar QToolButton#langIndicator {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    color: {t["text_muted"]};
    padding: 1px 8px;
    font-family: {MONO_STACK};
    font-size: {caption + 0.5}pt;
}}
QStatusBar QToolButton#branchIndicator:hover,
QStatusBar QToolButton#privacyIndicator:hover,
QStatusBar QToolButton#problemsIndicator:hover,
QStatusBar QToolButton#cursorIndicator:hover,
QStatusBar QToolButton#indentIndicator:hover,
QStatusBar QToolButton#encodingIndicator:hover,
QStatusBar QToolButton#eolIndicator:hover,
QStatusBar QToolButton#langIndicator:hover {{
    background: {t["surface_alt"]};
    border-color: {t["border"]};
    color: {t["text"]};
}}
QStatusBar QToolButton#branchIndicator:focus,
QStatusBar QToolButton#privacyIndicator:focus,
QStatusBar QToolButton#problemsIndicator:focus,
QStatusBar QToolButton#cursorIndicator:focus,
QStatusBar QToolButton#indentIndicator:focus,
QStatusBar QToolButton#encodingIndicator:focus,
QStatusBar QToolButton#eolIndicator:focus,
QStatusBar QToolButton#langIndicator:focus {{
    background: {t["surface_alt"]};
    border-color: {accent_border};
    color: {t["text"]};
}}
QStatusBar QToolButton#healthChip {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0;
    font-size: {caption}pt;
}}
QStatusBar QToolButton#healthChip:focus {{
    border-color: {accent_border};
}}
"""
