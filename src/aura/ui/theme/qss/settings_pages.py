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
from aura.ui.theme.palettes import LIGHT_THEMES, _mix_hex


def settings_pages_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    accent = t["accent"]
    muted = str(t.get("text_muted") or "#989aa3")
    text = str(t.get("text") or "#e8e9ee")
    surface = str(t.get("surface") or "#191a1f")
    surface_alt = str(t.get("surface_alt") or surface)
    border_strong = str(t.get("border_strong") or t.get("border") or "#34353d")
    icons_dir = (Path(__file__).absolute().parents[2] / "assets" / "icons").as_posix()

    stroke = _rgba("#0f172a", 0.30) if light else _rgba("#ffffff", 0.32)
    fill = "rgba(255, 255, 255, 0.94)" if light else "rgba(255, 255, 255, 0.09)"
    hover = _rgba(accent, 0.12)
    rule = _rgba("#0f172a", 0.07) if light else _rgba("#ffffff", 0.07)

    # Recessed well for form controls: dark at the lip, lit at the base.
    well_top = _mix_hex(surface, "#0f172a" if light else "#000000", 0.06 if light else 0.38)
    well_bottom = _mix_hex(surface, "#ffffff", 0.72 if light else 0.07)
    well_lip = _rgba("#0f172a", 0.20) if light else _rgba("#000000", 0.55)
    well_edge = _rgba("#ffffff", 0.70) if light else _rgba("#ffffff", 0.09)
    accent_soft = _rgba(accent, 0.55)
    menu_hover = _rgba(accent, 0.20)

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
    border-top-color: {well_lip};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_top}, stop:0.55 {fill}, stop:1 {fill});
}}
QFrame#settingsPage QCheckBox::indicator:hover {{
    border-color: {accent};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {hover}, stop:1 {fill});
}}
QFrame#settingsPage QCheckBox::indicator:focus,
QFrame#settingsPage QCheckBox:focus::indicator {{
    border-color: {accent};
    background: {hover};
}}
QFrame#settingsPage QCheckBox::indicator:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:1 {accent});
    border-color: {accent};
    border-top-color: {accent_soft};
    image: url({icons_dir}/check.svg);
}}
QFrame#settingsPage QCheckBox:disabled {{
    color: {muted};
}}

/* ---- Recessed controls: inputs, combos and spin boxes look pressed into
       the glass card, with a shaded lip on top and a lit edge underneath. */
QFrame#settingsPage QComboBox,
QFrame#settingsPage QLineEdit,
QFrame#settingsPage QSpinBox,
QFrame#settingsPage QDoubleSpinBox {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_top}, stop:0.55 {surface}, stop:1 {well_bottom});
    border: 1px solid {t.get("border") or stroke};
    border-top-color: {well_lip};
    border-bottom-color: {well_edge};
    border-radius: 10px;
    padding: 6px 12px;
    min-height: 22px;
    color: {text};
}}
QFrame#settingsPage QComboBox:hover,
QFrame#settingsPage QLineEdit:hover,
QFrame#settingsPage QSpinBox:hover,
QFrame#settingsPage QDoubleSpinBox:hover {{
    border-color: {accent_soft};
    border-top-color: {well_lip};
}}
QFrame#settingsPage QComboBox:focus,
QFrame#settingsPage QLineEdit:focus,
QFrame#settingsPage QSpinBox:focus,
QFrame#settingsPage QDoubleSpinBox:focus {{
    border: 1px solid {accent};
    border-top-color: {accent};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_top}, stop:1 {surface});
}}
QFrame#settingsPage QComboBox::drop-down {{
    border: none;
    width: 26px;
}}
QFrame#settingsPage QComboBox QAbstractItemView {{
    background: {surface_alt};
    color: {text};
    border: 1px solid {border_strong};
    border-radius: 10px;
    padding: 6px;
    outline: none;
    selection-background-color: {menu_hover};
}}
QFrame#settingsPage QComboBox QAbstractItemView::item {{
    padding: 6px 10px;
    border-radius: 7px;
    min-height: 22px;
}}
QFrame#settingsPage QComboBox QAbstractItemView::item:hover {{
    background: {menu_hover};
    color: {text};
}}

/* ---- Dialog controls share the same recessed wells --------------- */
QDialog#modelDialog QComboBox,
QDialog#modelDialog QLineEdit,
QDialog#modelDialog QSpinBox,
QDialog#modelDialog QDoubleSpinBox,
QDialog#historyDialog QComboBox,
QDialog#historyDialog QLineEdit,
QDialog#keybindingsDialog QComboBox,
QDialog#keybindingsDialog QLineEdit {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_top}, stop:0.55 {surface}, stop:1 {well_bottom});
    border: 1px solid {t.get("border") or stroke};
    border-top-color: {well_lip};
    border-bottom-color: {well_edge};
    border-radius: 10px;
    padding: 6px 12px;
    min-height: 22px;
    color: {text};
}}
QDialog#modelDialog QComboBox:hover,
QDialog#modelDialog QLineEdit:hover,
QDialog#modelDialog QSpinBox:hover,
QDialog#modelDialog QDoubleSpinBox:hover,
QDialog#historyDialog QComboBox:hover,
QDialog#historyDialog QLineEdit:hover,
QDialog#keybindingsDialog QComboBox:hover,
QDialog#keybindingsDialog QLineEdit:hover {{
    border-color: {accent_soft};
    border-top-color: {well_lip};
}}
QDialog#modelDialog QComboBox:focus,
QDialog#modelDialog QLineEdit:focus,
QDialog#modelDialog QSpinBox:focus,
QDialog#modelDialog QDoubleSpinBox:focus,
QDialog#historyDialog QComboBox:focus,
QDialog#historyDialog QLineEdit:focus,
QDialog#keybindingsDialog QComboBox:focus,
QDialog#keybindingsDialog QLineEdit:focus {{
    border: 1px solid {accent};
    border-top-color: {accent};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_top}, stop:1 {surface});
}}
QDialog#modelDialog QComboBox QAbstractItemView,
QDialog#historyDialog QComboBox QAbstractItemView,
QDialog#keybindingsDialog QComboBox QAbstractItemView {{
    background: {surface_alt};
    color: {text};
    border: 1px solid {border_strong};
    border-radius: 10px;
    padding: 6px;
    outline: none;
    selection-background-color: {menu_hover};
}}

QWidget#settingsBudgetRow QDoubleSpinBox {{
    min-width: 92px;
    max-width: 112px;
}}
QLabel#settingsSearchEmpty {{
    color: {muted};
    font-size: 8.5pt;
    padding: 8px 4px;
}}
QLabel#settingsUnit {{
    color: {muted};
    font-size: 8.5pt;
}}
"""
