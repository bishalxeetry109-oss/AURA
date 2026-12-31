"""Main section — the editor workspace chrome (context bar, tabs, breadcrumbs).

The agent dock and the full workspace pages already carry the Aurora Glass
language; this layer lifts the central editor section to the same standard:
a designed context bar with grouped tool capsules, accent-lit tabs, chip
breadcrumbs and a composited editor plane.

It is appended last in the stylesheet stack so these rules win over the
earlier base, clean, glass and depth passes.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.materials import material_for
from aura.ui.theme.palettes import LIGHT_THEMES, _mix_hex
from aura.ui.theme.qss.glass import glass_tokens


def main_section_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    g = glass_tokens(theme, t)
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    editor_bg = t["editor_bg"]
    surface = str(t.get("surface") or t.get("bg") or "#191a1f")
    surface_alt = str(t.get("surface_alt") or surface)
    text = t["text"]
    muted = t["text_muted"]
    material = material_for(theme)
    shadow_weight = max(0.04, min(0.8, float(material.shadow)))
    specular_weight = max(0.2, min(1.0, float(material.specular)))

    stroke_soft = (
        _rgba("#0f172a", min(0.18, 0.06 + shadow_weight * 0.4))
        if light
        else _rgba("#ffffff", min(0.16, 0.03 + shadow_weight * 0.11))
    )
    specular = (
        _rgba("#ffffff", 0.92)
        if light
        else _rgba("#ffffff", min(0.32, 0.23 * specular_weight / 0.88))
    )
    accent_12 = _rgba(accent, 0.12)
    accent_16 = _rgba(accent, 0.16)
    accent_25 = _rgba(accent, 0.25)
    accent_35 = _rgba(accent, 0.35)
    accent_45 = _rgba(accent, 0.45)
    accent_55 = _rgba(accent, 0.55)

    # Context bar: a quiet glass header that warms toward the accent on the left.
    if light:
        bar_left = _mix_hex("#ffffff", accent, 0.05)
        bar_mid = "#ffffff"
        bar_right = _mix_hex(surface_alt, "#ffffff", 0.5)
        crown = _mix_hex("#ffffff", accent, 0.14)
        crumb_floor = _mix_hex(editor_bg, surface_alt, 0.55)
    else:
        bar_left = _mix_hex(editor_bg, accent, 0.10)
        bar_mid = _mix_hex(editor_bg, "#ffffff", 0.02)
        bar_right = _mix_hex(surface, accent, 0.05)
        crown = _mix_hex(editor_bg, accent, 0.26)
        crumb_floor = _mix_hex(editor_bg, surface_alt, 0.25)

    return f"""
/* ======================================================
   Main section — editor workspace chrome (context bar, tabs, breadcrumbs)
   ====================================================== */

/* ---- Context bar above the editor groups ------------------------- */
QFrame#editorToolbar {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {bar_left}, stop:0.42 {bar_mid}, stop:1 {bar_right});
    border: none;
    border-bottom: 1px solid {stroke_soft};
}}
QWidget#editorToolbarBeacon,
QLabel#editorToolbarIcon {{
    background: transparent;
}}
QLabel#editorToolbarLabel {{
    color: {text};
    font-size: 9pt;
    font-weight: 600;
}}
QLabel#editorToolbarPath {{
    color: {muted};
    font-size: 8.25pt;
}}
QLabel#editorToolbarBadge {{
    color: {accent_soft};
    background: {accent_12};
    border: 1px solid {accent_35};
    border-radius: 7px;
    padding: 1px 7px;
    font-size: 7.25pt;
    font-weight: 600;
}}
QFrame#editorToolGroup {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 11px;
}}
QToolButton#editorToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 3px;
}}
QToolButton#editorToolButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:0.55 {accent_16}, stop:1 {accent_12});
    border: 1px solid {accent_45};
    border-top-color: {specular};
    border-bottom-color: {accent_25};
}}
QToolButton#editorToolButton:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_12}, stop:1 {accent_35});
    border: 1px solid {accent_55};
    border-top-color: {accent_55};
    border-bottom-color: {specular};
}}
QToolButton#editorToolButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:0.6 {accent_16}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_45};
    border-bottom-color: {specular};
}}
QFrame#editorToolbarSeparator {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 transparent, stop:0.5 {stroke_soft}, stop:1 transparent);
    border: none;
}}

/* ---- Tab corner actions ------------------------------------------ */
QToolButton#editorNewTabButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: {muted};
    font-size: 11pt;
}}
QToolButton#editorNewTabButton:hover {{
    background: {accent_16};
    border-color: {accent_45};
    color: {text};
}}

/* ---- Editor tabs: accent-lit active tab --------------------------- */
QTabWidget#editorTabs QTabBar::tab,
QTabWidget#editorTabsB QTabBar::tab,
QTabWidget#editorTabsC QTabBar::tab,
QTabWidget#editorTabsD QTabBar::tab,
QTabWidget#editorTabsE QTabBar::tab {{
    padding: 7px 16px 6px 12px;
    margin-top: 4px;
}}
QTabWidget#editorTabs QTabBar::tab:hover:!selected,
QTabWidget#editorTabsB QTabBar::tab:hover:!selected,
QTabWidget#editorTabsC QTabBar::tab:hover:!selected,
QTabWidget#editorTabsD QTabBar::tab:hover:!selected,
QTabWidget#editorTabsE QTabBar::tab:hover:!selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    color: {text};
    border: 1px solid {stroke_soft};
    border-bottom: none;
}}
QTabWidget#editorTabs QTabBar::tab:selected,
QTabWidget#editorTabsB QTabBar::tab:selected,
QTabWidget#editorTabsC QTabBar::tab:selected,
QTabWidget#editorTabsD QTabBar::tab:selected,
QTabWidget#editorTabsE QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {crown}, stop:0.58 {editor_bg}, stop:1 {editor_bg});
    color: {text};
    border: 1px solid {accent_35};
    border-top-color: {specular};
    border-bottom: 2px solid {accent};
    font-weight: 600;
}}

/* ---- Editor plane: active group gets a luminous rim --------------- */
QTabWidget#editorTabs[activeGroup="true"]::pane,
QTabWidget#editorTabsB[activeGroup="true"]::pane,
QTabWidget#editorTabsC[activeGroup="true"]::pane,
QTabWidget#editorTabsD[activeGroup="true"]::pane,
QTabWidget#editorTabsE[activeGroup="true"]::pane {{
    border: 1px solid {accent_45};
    border-top: 0;
}}

/* ---- Breadcrumb bar: quiet glass path chips ----------------------- */
QWidget#breadcrumbBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {editor_bg}, stop:1 {crumb_floor});
    border-bottom: 1px solid {stroke_soft};
    min-height: 26px;
    max-height: 26px;
}}
QToolButton#breadcrumbSegment {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    color: {muted};
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {accent_25};
    border-radius: 6px;
    padding: 1px 6px;
    font-size: 8.25pt;
    font-weight: 500;
}}
QToolButton#breadcrumbSegment:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border-color: {accent_45};
    border-top-color: {specular};
    color: {text};
}}
QLabel#breadcrumbFile {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:0.6 {g["glass_b"]}, stop:1 {g["glass_b"]});
    color: {text};
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {accent_25};
    border-radius: 6px;
    padding: 1px 6px;
    font-size: 8.25pt;
    font-weight: 600;
}}
QToolButton#breadcrumbSymbol {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    color: {muted};
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 6px;
    padding: 1px 6px;
    font-size: 8.25pt;
}}
QToolButton#breadcrumbSymbol:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border-color: {accent_45};
    color: {text};
}}
"""
