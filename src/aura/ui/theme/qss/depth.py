"""Luminous Depth — final workbench slab finish.

The editor stays opaque for code clarity; this layer only adds the rim and
containment that make it read as a physical plane above the ambient canvas.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.materials import material_for
from aura.ui.theme.palettes import LIGHT_THEMES, _mix_hex


def depth_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    editor_bg = t["editor_bg"]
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
    panel_shadow = (
        _rgba("#0f172a", shadow_weight) if light else _rgba("#000000", shadow_weight)
    )
    text = t["text"]
    muted = t["text_muted"]
    sidebar = str(t.get("sidebar") or t.get("bg") or "#15161a")
    surface = str(t.get("surface") or sidebar)
    surface_alt = str(t.get("surface_alt") or surface)
    dock_top = _mix_hex(sidebar, "#ffffff", 0.55 if light else 0.07)
    shadow_scale = max(0.55, shadow_weight / 0.40)
    dock_shadow = min(0.55, (0.02 if light else 0.30) * shadow_scale)
    dock_bottom = _mix_hex(sidebar, "#000000", dock_shadow)
    capsule_top = _mix_hex(surface_alt, "#ffffff", 0.45 if light else 0.06)
    capsule_bottom = _mix_hex(surface, "#000000", 0.0 if light else 0.04)
    if light:
        tab_top = _mix_hex(sidebar, "#0f172a", 0.055)
        tab_bottom = _mix_hex(sidebar, "#0f172a", 0.02)
    else:
        tab_top = _mix_hex(sidebar, "#ffffff", 0.11)
        tab_bottom = _mix_hex(sidebar, "#000000", 0.18)

    return f"""
/* ======================================================
   Luminous Depth — workbench slabs over the ambient stage
   ====================================================== */

QTabWidget#editorTabs::pane,
QTabWidget#editorTabsB::pane,
QTabWidget#editorTabsC::pane,
QTabWidget#editorTabsD::pane,
QTabWidget#editorTabsE::pane {{
    background: {editor_bg};
    border: 1px solid {stroke_soft};
    border-top: 0;
    border-bottom-left-radius: 12px;
    border-bottom-right-radius: 12px;
}}

QTabWidget#editorTabs QTabBar,
QTabWidget#editorTabsB QTabBar,
QTabWidget#editorTabsC QTabBar,
QTabWidget#editorTabsD QTabBar,
QTabWidget#editorTabsE QTabBar {{
    border-top: 1px solid {specular};
}}

QFrame#chatComposer {{
    border-radius: 18px;
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {panel_shadow};
}}
QFrame#chatComposer:focus-within {{
    border: 1px solid {_rgba(accent, 0.55)};
    border-top-color: {_rgba(accent_soft, 0.75)};
}}

QWidget#depthEmptyState {{
    background: transparent;
}}
QLabel#depthEmptyTitle {{
    color: {text};
    background: transparent;
    font-size: 10pt;
    font-weight: 600;
}}
QLabel#depthEmptySubtitle {{
    color: {muted};
    background: transparent;
    font-size: 8.5pt;
}}

/* Living Chrome — the status dock reads as a raised glass shelf */
QStatusBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {dock_top}, stop:0.45 {sidebar}, stop:1 {dock_bottom});
    border-top: 1px solid {specular};
}}
QWidget#statusBeacon {{
    background: transparent;
    margin: 0 2px;
}}
/* The command capsule floats on the title strip: lit top edge, shaded base. */
QToolButton#commandCenter {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {capsule_top}, stop:1 {capsule_bottom});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {panel_shadow};
}}
QToolButton#commandCenter:hover {{
    border-color: {_rgba(accent, 0.55)};
    border-top-color: {specular};
    color: {text};
}}
QToolButton#commandCenter:pressed {{
    background: {surface};
}}

/* Panel headers are physical tabs: lit top edge, accent pillar, shaded base */
QToolButton#openEditorsHeader,
QToolButton#outlineHeader,
QToolButton#explorerSectionHeader {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {tab_top}, stop:1 {tab_bottom});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-left: 2px solid {_rgba(accent, 0.55)};
    border-radius: 5px 7px 7px 5px;
    padding: 2px 6px;
}}
QToolButton#openEditorsHeader:hover,
QToolButton#outlineHeader:hover,
QToolButton#explorerSectionHeader:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {_rgba(accent, 0.18)}, stop:0.6 {tab_top}, stop:1 {tab_bottom});
    border-left: 2px solid {_rgba(accent, 0.9)};
    color: {text};
}}

/* Tab close affordance: a small raised chip on hover, matching the tabs */
QTabBar::close-button {{
    border-radius: 5px;
    padding: 1px;
}}
QTabBar::close-button:hover {{
    background: {_rgba(accent, 0.22)};
    border: 1px solid {_rgba(accent, 0.55)};
}}
QTabBar::close-button:pressed {{
    background: {_rgba(accent, 0.38)};
}}
QTabBar::close-button:focus {{
    background: {_rgba(accent, 0.16)};
    border: 1px solid {_rgba(accent, 0.80)};
}}

/* Side-by-side diff handle: a lit divider between the two planes */
QSplitter#diffSplitter::handle {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {tab_top}, stop:0.5 {tab_bottom}, stop:1 {tab_top});
}}
QSplitter#diffSplitter::handle:hover {{
    background: {_rgba(accent, 0.35)};
}}
"""
