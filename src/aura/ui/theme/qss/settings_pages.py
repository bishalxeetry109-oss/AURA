"""Settings pages — grouped rows, bare toggles and unit labels.

The settings card is one glass slab; this layer gives the rows inside it a
quiet rhythm: small uppercase-weight group titles separating Look / Layout /
Typography / Display / Editing / On save, and a bare checkbox as the control
column for boolean rows so the row label carries the wording.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.palettes import LIGHT_THEMES


def settings_pages_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    accent = t["accent"]
    muted = str(t.get("text_muted") or "#989aa3")
    icons_dir = (Path(__file__).resolve().parents[2] / "assets" / "icons").as_posix()

    stroke = _rgba("#0f172a", 0.30) if light else _rgba("#ffffff", 0.32)
    fill = "rgba(255, 255, 255, 0.94)" if light else "rgba(255, 255, 255, 0.09)"
    hover = _rgba(accent, 0.12)
    rule = _rgba("#0f172a", 0.07) if light else _rgba("#ffffff", 0.07)

    return f"""
/* ======================================================
   Settings pages — grouped rows, bare toggles, unit labels
   ====================================================== */

QLabel#settingsGroupTitle {{
    color: {muted};
    font-size: 7.75pt;
    font-weight: 700;
    padding: 14px 2px 2px 2px;
    border-bottom: 1px solid {rule};
    margin-bottom: 4px;
}}

QFrame#settingsPage QCheckBox {{
    padding: 3px 4px;
    spacing: 8px;
}}
QFrame#settingsPage QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid {stroke};
    background: {fill};
}}
QFrame#settingsPage QCheckBox::indicator:hover {{
    border-color: {accent};
    background: {hover};
}}
QFrame#settingsPage QCheckBox::indicator:focus {{
    border-color: {accent};
}}
QFrame#settingsPage QCheckBox::indicator:checked {{
    background-color: {accent};
    border-color: {accent};
    image: url({icons_dir}/check.svg);
}}
QFrame#settingsPage QCheckBox:disabled {{
    color: {muted};
}}

QWidget#settingsBudgetRow QDoubleSpinBox {{
    min-width: 92px;
    max-width: 112px;
}}
QLabel#settingsUnit {{
    color: {muted};
    font-size: 8.5pt;
}}
"""
