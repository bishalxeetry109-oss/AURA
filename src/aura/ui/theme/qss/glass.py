"""Aurora Glass — premium 3D glassmorphic layer (final polish pass).

Appended after every other theme layer so it is the final word on shell chrome.
Translucent gradient surfaces, specular top edges, soft inner shadows and
accent glow rings give the workbench a layered frosted-glass depth while the
editor, terminal and code blocks stay opaque for readability.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.materials import foreground_for
from aura.ui.theme.palettes import LIGHT_THEMES


def _glass_tokens(theme: str, t: dict[str, Any]) -> dict[str, str]:
    light = theme in LIGHT_THEMES
    fg = foreground_for(theme)
    thumb_scale = max(0.5, min(1.4, float(fg.get("mote_alpha", 1.0))))
    thumb_hover_scale = max(0.4, min(1.5, float(fg.get("glint_rate", 1.0))))
    if light:
        return {
            "panel_a": "rgba(255, 255, 255, 0.82)",
            "panel_b": "rgba(255, 255, 255, 0.54)",
            "panel_c": "rgba(255, 255, 255, 0.72)",
            "glass_a": "rgba(255, 255, 255, 0.90)",
            "glass_b": "rgba(255, 255, 255, 0.56)",
            "glass_hover": "rgba(255, 255, 255, 0.97)",
            "stroke": "rgba(255, 255, 255, 0.95)",
            "stroke_soft": "rgba(15, 23, 42, 0.10)",
            "specular": "rgba(255, 255, 255, 1.00)",
            "shade": "rgba(15, 23, 42, 0.12)",
            "fill_hi": "rgba(255, 255, 255, 0.88)",
            "fill_lo": "rgba(255, 255, 255, 0.50)",
            "recess_hi": "rgba(15, 23, 42, 0.07)",
            "recess_mid": "rgba(15, 23, 42, 0.03)",
            "recess_lo": "rgba(255, 255, 255, 0.72)",
            "popover_a": "rgba(255, 255, 255, 0.97)",
            "popover_b": "rgba(244, 246, 252, 0.95)",
            "tab_a": "rgba(255, 255, 255, 0.96)",
            "tab_b": t["editor_bg"],
            "inset_hi": "rgba(15, 23, 42, 0.08)",
            "inset_lo": "rgba(255, 255, 255, 0.96)",
            "thumb": "rgba(15, 23, 42, 0.22)",
            "thumb_hover": "rgba(15, 23, 42, 0.35)",
            "thumb_a": f"rgba(15, 23, 42, {min(0.22, 0.15 * thumb_scale):.2f})",
            "thumb_b": f"rgba(15, 23, 42, {min(0.34, 0.26 * thumb_scale):.2f})",
            "thumb_hi_a": f"rgba(15, 23, 42, {min(0.38, 0.28 * thumb_hover_scale):.2f})",
            "thumb_hi_b": f"rgba(15, 23, 42, {min(0.55, 0.42 * thumb_hover_scale):.2f})",
            "thumb_border": "rgba(15, 23, 42, 0.10)",
        }
    return {
        "panel_a": "rgba(255, 255, 255, 0.075)",
        "panel_b": "rgba(255, 255, 255, 0.020)",
        "panel_c": "rgba(255, 255, 255, 0.045)",
        "glass_a": "rgba(255, 255, 255, 0.085)",
        "glass_b": "rgba(255, 255, 255, 0.028)",
        "glass_hover": "rgba(255, 255, 255, 0.125)",
        "stroke": "rgba(255, 255, 255, 0.16)",
        "stroke_soft": "rgba(255, 255, 255, 0.085)",
        "specular": "rgba(255, 255, 255, 0.24)",
        "shade": "rgba(0, 0, 0, 0.40)",
        "fill_hi": "rgba(255, 255, 255, 0.075)",
        "fill_lo": "rgba(255, 255, 255, 0.016)",
        "recess_hi": "rgba(0, 0, 0, 0.32)",
        "recess_mid": "rgba(0, 0, 0, 0.14)",
        "recess_lo": "rgba(255, 255, 255, 0.045)",
        "popover_a": "rgba(25, 28, 44, 0.94)",
        "popover_b": "rgba(12, 14, 24, 0.96)",
        "tab_a": "rgba(255, 255, 255, 0.085)",
        "tab_b": t["editor_bg"],
        "inset_hi": "rgba(0, 0, 0, 0.36)",
        "inset_lo": "rgba(255, 255, 255, 0.055)",
        "thumb": "rgba(255, 255, 255, 0.20)",
        "thumb_hover": "rgba(255, 255, 255, 0.34)",
        "thumb_a": f"rgba(255, 255, 255, {min(0.16, 0.09 * thumb_scale):.2f})",
        "thumb_b": f"rgba(255, 255, 255, {min(0.34, 0.22 * thumb_scale):.2f})",
        "thumb_hi_a": f"rgba(255, 255, 255, {min(0.32, 0.21 * thumb_hover_scale):.2f})",
        "thumb_hi_b": f"rgba(255, 255, 255, {min(0.52, 0.38 * thumb_hover_scale):.2f})",
        "thumb_border": "rgba(255, 255, 255, 0.16)",
    }


def glass_qss(theme: str, t: dict[str, Any]) -> str:
    """Final glassmorphic pass for one concrete theme."""
    g = _glass_tokens(theme, t)
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    accent_strong = t.get("accent_strong", accent)
    error = t["error"]
    text = t["text"]
    muted = t["text_muted"]
    primary_fg = "#061018" if theme == "cyber" else "#ffffff"

    accent_12 = _rgba(accent, 0.12)
    accent_25 = _rgba(accent, 0.25)
    accent_35 = _rgba(accent, 0.35)
    accent_45 = _rgba(accent, 0.45)
    accent_55 = _rgba(accent, 0.55)
    accent_70 = _rgba(accent, 0.70)
    accent_soft_70 = _rgba(accent_soft, 0.70)
    accent_strong_90 = _rgba(accent_strong, 0.90)
    editor_bg = t["editor_bg"]

    return f"""
/* ======================================================
   Aurora Glass — premium 3D glassmorphic layer
   ====================================================== */

/* Ambient aurora canvas glows through every shell surface */
QMainWindow,
QWidget#shellContainer,
QStackedWidget,
QWidget#modelsPagePanel,
QWidget#historyPage,
QWidget#problemsPanel,
QWidget#settingsPage,
QWidget#editorSplitContainer,
QWidget#pageSurface {{
    background: transparent;
}}

/* ---- Top chrome: frosted command bar ------------------------------ */
QMenuBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:0.55 {g["glass_b"]}, stop:1 {g["glass_a"]});
    border-bottom: 1px solid {g["stroke"]};
    padding: 2px 6px;
}}
QMenuBar::item {{
    padding: 4px 8px;
    border: 1px solid transparent;
    border-radius: 8px;
}}
QMenuBar::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_hover"]}, stop:1 {g["glass_a"]});
    border: 1px solid {accent_45};
    border-top-color: {g["specular"]};
    color: {text};
}}
QMenuBar::item:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["recess_hi"]}, stop:1 {g["glass_a"]});
    border: 1px solid {accent_55};
    border-top-color: {g["recess_hi"]};
    padding-top: 5px;
    color: {text};
}}
QFrame#kali-titlebar {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {g["stroke_soft"]};
}}
QToolButton#commandCenter {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:0.55 {g["glass_b"]}, stop:1 {g["glass_a"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-bottom-color: {accent_25};
    border-radius: 12px;
    padding: 2px 52px 2px 12px;
    color: {muted};
    font-size: 8.5pt;
}}
QLabel#commandCenterKey {{
    background: {g["glass_b"]};
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 5px;
    color: {t["text_faint"]};
    font-family: {t.get("mono_stack") or '"JetBrains Mono", Consolas, monospace'};
    font-size: 7pt;
    font-weight: 600;
}}
QToolButton#commandCenter:hover {{
    background: {g["glass_hover"]};
    border: 1px solid {accent_45};
    border-top-color: {g["specular"]};
    color: {text};
}}
QToolButton#titleLayoutButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 0;
}}
QToolButton#titleLayoutButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
}}
QToolButton#titleLayoutButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
}}
QToolButton#titleLayoutButton:focus {{
    border: 1px solid {accent_70};
}}
QLabel#titleProjectChip, QToolButton#titleProjectChip {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 10px;
    padding: 0 10px;
    color: {muted};
    font-size: 8pt;
    font-weight: 600;
}}
QToolButton#titleProjectChip:hover {{
    background: {g["glass_hover"]};
    border-color: {accent_45};
    color: {text};
}}
QToolButton#titleProjectChip::menu-indicator {{
    image: none;
    width: 0px;
}}
QToolButton#kali-win-btn, QToolButton#kali-win-close {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["recess_hi"]}, stop:0.55 {g["recess_mid"]}, stop:1 {g["recess_lo"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["recess_hi"]};
    border-bottom-color: {g["specular"]};
    border-radius: 9px;
    color: {muted};
}}
QToolButton#kali-win-btn:hover, QToolButton#kali-win-close:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_hover"]}, stop:0.6 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-bottom-color: {accent_45};
    color: {text};
}}
QToolButton#kali-win-btn:pressed, QToolButton#kali-win-close:pressed {{
    background: {g["recess_mid"]};
    border-top-color: {g["recess_hi"]};
    border-bottom-color: {g["stroke_soft"]};
}}
QToolButton#kali-win-close:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {_rgba("#ffffff", 0.24)}, stop:0.45 {error}, stop:1 {error});
    border-color: {error};
    border-top-color: {_rgba("#ffffff", 0.55)};
    color: #ffffff;
}}

/* ---- Activity rail: vertical frosted bar ------------------------- */
QToolBar#navRail {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g["panel_a"]}, stop:0.5 {g["panel_b"]}, stop:1 {g["panel_c"]});
    border: none;
    border-right: 1px solid {g["stroke_soft"]};
    padding: 6px 4px;
    spacing: 4px;
}}
QToolButton#railButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 12px;
    padding: 0;
}}
QToolButton#railButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
}}
QToolButton#railButton:pressed {{
    background: {g["recess_mid"]};
    border-color: {g["inset_hi"]};
}}
QToolButton#railButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
    border-radius: 12px;
    padding: 0;
    color: {accent_soft};
}}
QFrame#railSeparator {{
    background: {g["stroke_soft"]};
}}

/* ---- Docks: layered glass panels --------------------------------- */
QDockWidget {{
    background: transparent;
}}
QDockWidget#dock_explorer {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {g["panel_a"]}, stop:0.55 {g["panel_b"]}, stop:1 {g["panel_c"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 14px;
}}
QDockWidget#dock_explorer[side="right"] {{
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
}}
QDockWidget#dock_explorer > QWidget {{
    background: transparent;
}}
QDockWidget#dock_agent {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["panel_a"]}, stop:0.5 {g["panel_b"]}, stop:1 {g["panel_c"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 14px;
}}
QDockWidget#dock_terminal {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["panel_a"]}, stop:1 {g["panel_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 14px;
}}
QDockWidget#dock_terminal[side="right"] {{
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
}}
QDockWidget#dock_terminal[side="top"] {{
    border: 1px solid {g["stroke_soft"]};
    border-bottom-color: {g["specular"]};
    border-top-left-radius: 0;
    border-top-right-radius: 0;
}}
QDockWidget#dock_terminal > QWidget {{
    background: transparent;
}}
QStatusBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["panel_a"]}, stop:0.55 {g["panel_c"]}, stop:1 {g["panel_b"]});
    border-top: 1px solid {g["specular"]};
    border-bottom: none;
    color: {muted};
}}
QStatusBar::item {{ border: none; }}
QWidget#toastStack {{
    background: transparent;
}}
QWidget#dockTitleBar {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {g["stroke_soft"]};
}}
QLabel#dockTitleLabel {{
    color: {muted};
    font-size: 8pt;
    font-weight: 600;
    border-left: 2px solid {accent_55};
    padding-left: 7px;
}}
QToolButton#dockTitleButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
}}
QToolButton#dockTitleButton:hover {{
    background: {g["glass_hover"]};
    border-color: {g["stroke_soft"]};
}}

/* ---- Left sidebar: transparent so the panel gradient reads ------ */
QWidget#explorerPanel,
QWidget#explorerTabRow,
QWidget#explorerFilterBar,
QWidget#explorerActionBar,
QWidget#openEditorsHeaderRow,
QWidget#outlineHeaderRow,
QWidget#timelineHeaderRow,
QWidget#debugSection,
QWidget#debugSectionHeaderRow,
QWidget#contextSidebar,
QWidget#sessionsSidebar {{
    background: transparent;
    border: none;
}}
#projectSelector {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 12px;
}}
QTreeView#explorerTree {{
    background: transparent;
    border: none;
}}
QTreeView#explorerTree::item {{
    padding: 4px 8px;
    margin: 0 6px;
    border-radius: 8px;
    color: {muted};
}}
QTreeView#explorerTree::item:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    color: {text};
}}
QTreeView#explorerTree::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_35}, stop:1 {accent_12});
    color: {text};
}}
QToolButton#explorerTabButton {{
    border-radius: 9px;
    border: 1px solid transparent;
}}
QToolButton#explorerTabButton:hover {{
    background: {g["glass_hover"]};
    border-color: {g["stroke_soft"]};
}}
QToolButton#explorerTabButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
}}

/* ---- Editor tabs: glass strip with a raised active tab ----------- */
QTabWidget#editorTabs,
QTabWidget#editorTabsB,
QTabWidget#editorTabsC, QTabWidget#editorTabsD {{
    background: transparent;
}}
QTabWidget#editorTabs QTabBar,
QTabWidget#editorTabsB QTabBar,
QTabWidget#editorTabsC QTabBar, QTabWidget#editorTabsD QTabBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["panel_a"]}, stop:1 {g["panel_b"]});
    border-bottom: 1px solid {g["stroke_soft"]};
}}
QTabWidget#editorTabs QTabBar::tab,
QTabWidget#editorTabsB QTabBar::tab,
QTabWidget#editorTabsC QTabBar::tab, QTabWidget#editorTabsD QTabBar::tab {{
    background: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-bottom: none;
    border-top-left-radius: 11px;
    border-top-right-radius: 11px;
    padding: 7px 14px 6px 14px;
    margin-top: 4px;
}}
QTabWidget#editorTabs QTabBar::tab:hover:!selected,
QTabWidget#editorTabsB QTabBar::tab:hover:!selected,
QTabWidget#editorTabsC QTabBar::tab:hover:!selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    color: {text};
    border: 1px solid {g["stroke_soft"]};
    border-bottom: none;
}}
QTabWidget#editorTabs QTabBar::tab:selected,
QTabWidget#editorTabsB QTabBar::tab:selected,
QTabWidget#editorTabsC QTabBar::tab:selected, QTabWidget#editorTabsD QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["tab_a"]}, stop:0.65 {editor_bg}, stop:1 {editor_bg});
    color: {text};
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-bottom: 2px solid {accent};
    font-weight: 500;
}}
QWidget#editorTabCorner {{
    background: transparent;
}}
QToolButton#editorTabListButton, QToolButton#splitOpenButton, QToolButton#splitCloseButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: {muted};
}}
QToolButton#editorTabListButton:hover, QToolButton#splitOpenButton:hover,
QToolButton#splitCloseButton:hover {{
    background: {g["glass_hover"]};
    border-color: {g["stroke_soft"]};
    color: {text};
}}

/* ---- Bottom panel tabs ------------------------------------------- */
QTabWidget#kali-bottom-tabs {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:0.35 {g["glass_b"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 14px;
    margin: 4px;
}}
QTabWidget#kali-bottom-tabs::pane {{
    background: transparent;
    border: none;
}}
QTabWidget#kali-bottom-tabs QTabBar {{
    background: transparent;
}}
QTabWidget#kali-bottom-tabs QTabBar::tab {{
    background: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 5px 12px;
    margin: 4px 2px;
}}
QTabWidget#kali-bottom-tabs QTabBar::tab:hover:!selected {{
    background: {g["glass_hover"]};
    color: {text};
}}
QTabWidget#kali-bottom-tabs QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:0.7 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-bottom: 2px solid {accent};
    color: {text};
    font-weight: 600;
}}

/* ---- Generic tabs: same glass pill grammar ------------------------ */
QTabBar {{
    background: transparent;
}}
QTabBar::tab {{
    background: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 6px 12px;
}}
QTabBar::tab:hover:!selected {{
    background: {g["glass_hover"]};
    color: {text};
}}
QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    color: {text};
}}

/* ---- Cards: frosted glass tiles --------------------------------- */
QFrame#kali-panel-3d, QWidget#kali-panel-3d, QFrame#kali-card-3d, QWidget#kali-card-3d,
QFrame#contextCard, QFrame#panelCard, QFrame#settingsCard,
QFrame#toolCard, QFrame#thoughtCard, QFrame#planCard,
QFrame#emptyStateCard, QFrame#welcomeCard, QFrame#resultCard, QFrame#taskCard,
QFrame#approvalCard, QFrame#activityRow, QFrame#kali-empty-card, QFrame#kali-trace-3d,
QFrame#kali-code-block-3d, QGroupBox {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:0.55 {g["glass_b"]}, stop:1 {g["glass_a"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 14px;
}}
QFrame#kali-empty-card, QFrame#emptyStateCard {{
    background: transparent;
    border: none;
}}

/* ---- Inputs: recessed glass wells with a focus glow -------------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QFontComboBox {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["recess_hi"]}, stop:0.35 {g["recess_mid"]}, stop:1 {g["recess_lo"]});
    color: {text};
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["inset_hi"]};
    border-bottom-color: {g["inset_lo"]};
    border-radius: 10px;
    padding: 5px 10px;
    min-height: 24px;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QFontComboBox:hover {{
    border-color: {g["stroke"]};
    border-top-color: {g["inset_hi"]};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QFontComboBox:focus {{
    background: {g["glass_b"]};
    border: 1px solid {accent_70};
    border-top-color: {accent_45};
}}
QComboBox QAbstractItemView {{
    background: {g["popover_a"]};
    border: 1px solid {g["stroke"]};
    border-radius: 12px;
    padding: 4px;
}}
QLineEdit#paletteInput {{
    background: transparent;
    border: none;
    border-top-color: transparent;
    border-bottom-color: transparent;
}}
QLineEdit#paletteInput:focus {{
    background: transparent;
    border: none;
}}
QLineEdit#searchBar, QLineEdit#explorerFilterInput, QLineEdit#gitCommitInput,
QLineEdit#sessionsSearch, QLineEdit#settingsSearch {{
    border-radius: 10px;
}}

/* ---- Buttons: raised glass at rest, lift on hover, sink on press -- */
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 10px;
    padding: 5px 13px;
    color: {text};
}}
QPushButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_hover"]}, stop:1 {g["glass_b"]});
    border-color: {g["stroke"]};
    border-top-color: {g["specular"]};
}}
QPushButton:pressed {{
    background: {g["recess_mid"]};
    border-color: {g["inset_hi"]};
}}
QPushButton:disabled {{
    background: {g["glass_b"]};
    border-color: {g["stroke_soft"]};
    color: {t["text_faint"]};
}}
QPushButton[primary="true"], QPushButton#kali-btn-primary-3d, QToolButton#kali-btn-primary-3d,
QPushButton#compactButton[primary="true"], QPushButton#gitCommitButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:0.45 {accent}, stop:1 {accent_strong});
    border: 1px solid {accent_strong_90};
    border-top-color: {accent_soft};
    border-radius: 10px;
    color: {primary_fg};
    font-weight: 600;
}}
QPushButton[primary="true"]:hover, QPushButton#kali-btn-primary-3d:hover:!disabled,
QToolButton#kali-btn-primary-3d:hover:!disabled, QPushButton#compactButton[primary="true"]:hover,
QPushButton#gitCommitButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:1 {accent});
    border: 1px solid {accent_soft};
}}
QToolButton#gitCommitMenuButton {{
    background: {g["glass_a"]};
    border: 1px solid {g["stroke_soft"]};
    border-radius: 10px;
    color: {muted};
    padding: 0px 5px;
    min-width: 22px;
}}
QToolButton#gitCommitMenuButton:hover {{
    background: {g["glass_hover"]};
    border-color: {g["stroke"]};
    color: {t["text"]};
}}
QToolButton#gitCommitMenuButton::menu-indicator {{ image: none; width: 0px; }}
QPushButton#kali-btn-ghost-3d, QToolButton#kali-btn-ghost-3d,
QPushButton#kali-btn-secondary-3d, QToolButton#kali-btn-secondary-3d {{
    background: transparent;
    border: 1px solid transparent;
    color: {muted};
}}
QPushButton#kali-btn-ghost-3d:hover:!disabled, QToolButton#kali-btn-ghost-3d:hover:!disabled,
QPushButton#kali-btn-secondary-3d:hover:!disabled, QToolButton#kali-btn-secondary-3d:hover:!disabled {{
    background: {g["glass_hover"]};
    border: 1px solid {g["stroke_soft"]};
    color: {text};
}}
QPushButton#welcomeAction {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 14px;
}}
QPushButton#welcomeAction:hover {{
    background: {g["glass_hover"]};
    border-color: {accent_45};
}}

/* ---- Menus, tooltips, popovers: frosted floating glass ----------- */
QMenu {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["popover_a"]}, stop:1 {g["popover_b"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-radius: 13px;
    padding: 6px;
}}
QMenu::item {{
    border-radius: 8px;
    padding: 6px 22px 6px 10px;
}}
QMenu::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_25};
    color: {text};
}}
QMenu::separator {{
    background: {g["stroke_soft"]};
    height: 1px;
    margin: 5px 8px;
}}
QToolTip {{
    background: {g["popover_b"]};
    color: {text};
    border: 1px solid {g["stroke"]};
    border-radius: 8px;
    padding: 5px 9px;
}}
QFrame#paletteSurface, QFrame#switcherSurface {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {g["popover_a"]}, stop:0.55 {g["popover_b"]}, stop:1 {g["popover_a"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-radius: 16px;
}}
QWidget#notificationToast {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["popover_a"]}, stop:1 {g["popover_b"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-radius: 14px;
}}

/* ---- Extensions marketplace card action ------------------------- */
QToolButton#extensionAction[primary="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:0.45 {accent}, stop:1 {accent_strong});
    border: 1px solid {accent_strong_90};
    border-top-color: {accent_soft};
    border-radius: 9px;
    color: {primary_fg};
    font-weight: 600;
}}
QToolButton#extensionAction[primary="true"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:1 {accent});
    border: 1px solid {accent_soft};
    color: {primary_fg};
}}

/* ---- Dialogs: deep glass sheets ---------------------------------- */
QDialog#modelDialog, QDialog#historyDialog, QDialog#keybindingsDialog, QDialog#diffReviewDialog {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {g["popover_a"]}, stop:1 {g["popover_b"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-radius: 18px;
}}

/* ---- Lists & trees ------------------------------------------------ */
QTreeView, QTreeWidget, QListView, QListWidget, QTableView, QTableWidget {{
    background: {g["recess_lo"]};
    border: 1px solid {g["stroke_soft"]};
    border-radius: 12px;
}}
QTreeView::item:selected, QTreeWidget::item:selected, QListView::item:selected,
QListWidget::item:selected, QTableView::item:selected, QTableWidget::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_35}, stop:1 {accent_12});
    color: {text};
}}
QListWidget#paletteList {{
    background: transparent;
    border: none;
}}
QListWidget#paletteList::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_25};
    border-radius: 10px;
}}
QWidget#switcherHeader {{
    background: transparent;
}}
QLabel#switcherTitle {{
    color: {muted};
    font-size: 8pt;
    font-weight: 600;
}}

/* ---- Status bar: floating glass ribbon ---------------------------- */
QStatusBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["panel_a"]}, stop:1 {g["panel_b"]});
    border-top: 1px solid {g["stroke_soft"]};
    color: {muted};
}}
QStatusBar::item {{
    border: none;
}}
QStatusBar QLabel {{
    background: transparent;
}}
QStatusBar QLabel#projectIndicator,
QStatusBar QLabel#indexIndicator,
QStatusBar QLabel#modelIndicator,
QStatusBar QLabel#usageIndicator,
QStatusBar QLabel#costIndicator,
QStatusBar QLabel#agentIndicator {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 8px;
    padding: 1px 8px;
    margin: 0 2px;
}}
QStatusBar QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 0 7px;
    color: {muted};
}}
QStatusBar QLabel#projectIndicator:hover,
QStatusBar QLabel#indexIndicator:hover,
QStatusBar QLabel#modelIndicator:hover,
QStatusBar QLabel#usageIndicator:hover,
QStatusBar QLabel#costIndicator:hover,
QStatusBar QLabel#agentIndicator:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_hover"]}, stop:1 {g["glass_a"]});
    border-color: {accent_45};
    border-top-color: {g["specular"]};
}}
QStatusBar QToolButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_hover"]}, stop:1 {g["glass_a"]});
    border: 1px solid {accent_45};
    border-top-color: {g["specular"]};
    color: {text};
}}
QStatusBar QToolButton:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["recess_hi"]}, stop:1 {g["glass_a"]});
    border: 1px solid {accent_55};
    border-top-color: {g["recess_hi"]};
    padding-top: 2px;
    color: {text};
}}
QStatusBar QToolButton:focus {{
    border: 1px solid {accent_55};
    color: {text};
}}
QStatusBar QToolButton#notificationButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 2px 8px;
}}
QStatusBar QToolButton#notificationButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_hover"]}, stop:1 {g["glass_a"]});
    border: 1px solid {accent_45};
    border-top-color: {g["specular"]};
    color: {text};
}}

/* ---- Dock gaps: the aurora canvas separates floating glass panels - */
QMainWindow::separator {{
    background: transparent;
    width: 6px;
    height: 6px;
}}
QMainWindow::separator:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_55}, stop:1 {accent_25});
    border-radius: 3px;
}}

/* ---- Splitters: hairline with glowing hover ---------------------- */
QSplitter::handle {{
    background-color: {g["stroke_soft"]};
}}
QSplitter::handle:hover {{
    background-color: {accent_55};
}}
QSplitter#editorSplitter::handle {{
    background: transparent;
}}
QSplitter#editorSplitter::handle:hover {{
    background: {accent_45};
}}

/* ---- Scrollbars: luminous glass pills ---------------------------- */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g["thumb_a"]}, stop:0.5 {g["thumb_b"]}, stop:1 {g["thumb_a"]});
    border: 1px solid {g["thumb_border"]};
    border-top-color: {g["specular"]};
    border-radius: 4px;
    min-height: 32px;
    margin: 2px;
}}
QScrollBar::handle:vertical:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g["thumb_hi_a"]}, stop:0.5 {g["thumb_hi_b"]}, stop:1 {g["thumb_hi_a"]});
    border-color: {accent_45};
    border-top-color: {g["specular"]};
}}
QScrollBar::handle:vertical:pressed {{
    background: {g["thumb_hover"]};
    border-color: {accent_soft};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["thumb_a"]}, stop:0.5 {g["thumb_b"]}, stop:1 {g["thumb_a"]});
    border: 1px solid {g["thumb_border"]};
    border-top-color: {g["specular"]};
    border-radius: 4px;
    min-width: 32px;
    margin: 2px;
}}
QScrollBar::handle:horizontal:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["thumb_hi_a"]}, stop:0.5 {g["thumb_hi_b"]}, stop:1 {g["thumb_hi_a"]});
    border-color: {accent_45};
    border-top-color: {g["specular"]};
}}
QScrollBar::handle:horizontal:pressed {{
    background: {g["thumb_hover"]};
    border-color: {accent_soft};
}}
/* Focus-lit thumb: the scroll area holding keyboard focus brightens its handle */
QScrollBar[depthFocus="true"]::handle:vertical {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g["thumb_hi_a"]}, stop:0.5 {g["thumb_hi_b"]}, stop:1 {g["thumb_hi_a"]});
    border: 1px solid {accent_45};
    border-top-color: {g["specular"]};
}}
QScrollBar[depthFocus="true"]::handle:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["thumb_hi_a"]}, stop:0.5 {g["thumb_hi_b"]}, stop:1 {g["thumb_hi_a"]});
    border: 1px solid {accent_45};
    border-top-color: {g["specular"]};
}}
QScrollBar[depthFocus="true"]::handle:vertical:hover,
QScrollBar[depthFocus="true"]::handle:horizontal:hover {{
    background: {g["thumb_hover"]};
    border-color: {accent_70};
}}
/* Typing echo: a keypress in the focused scroll area pulses its thumb */
QScrollBar[depthPulse="true"]::handle:vertical {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g["thumb_hi_a"]}, stop:0.5 {g["thumb_hi_b"]}, stop:1 {g["thumb_hi_a"]});
    border: 1px solid {accent_70};
    border-top-color: {g["specular"]};
}}
QScrollBar[depthPulse="true"]::handle:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["thumb_hi_a"]}, stop:0.5 {g["thumb_hi_b"]}, stop:1 {g["thumb_hi_a"]});
    border: 1px solid {accent_70};
    border-top-color: {g["specular"]};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0px;
    height: 0px;
    background: none;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}

/* ---- Editor chrome (editor body stays opaque for readability) ---- */
QWidget#breadcrumbBar {{
    background: transparent;
    border-bottom: 1px solid {g["stroke_soft"]};
}}
QWidget#find_bar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["popover_a"]}, stop:1 {g["popover_b"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-radius: 12px;
}}
QDialog#modelDialog QGroupBox, QDialog#historyDialog QGroupBox {{
    border-radius: 12px;
}}

/* ---- Settings, models and history pages -------------------------- */
QWidget#settingsNavigation {{
    background: transparent;
    border-right: 1px solid {g["stroke_soft"]};
}}
QPlainTextEdit#settingsJsonEditor {{
    background: {g["recess_lo"]};
    border: 1px solid {g["stroke_soft"]};
    border-radius: 12px;
}}

/* ---- Welcome surface: live aurora stage with 3D glass hero ------- */
QWidget#welcomeOverlay {{
    background: transparent;
}}
QLabel#welcomeSubtitle {{
    color: {muted};
    font-size: 9.75pt;
}}
QLabel#heroCardTitle {{
    color: {text};
    font-size: 9.75pt;
    font-weight: 600;
}}
QLabel#heroCardDesc {{
    color: {muted};
    font-size: 8.25pt;
}}
QLabel#heroShortcut {{
    color: {muted};
    background: {g["glass_a"]};
    border: 1px solid {g["stroke_soft"]};
    border-radius: 7px;
    padding: 2px 7px;
    font-size: 8pt;
}}
QLabel#heroHints {{
    color: {muted};
    font-size: 8.25pt;
}}
QWidget#heroHints {{
    background: transparent;
}}
QLabel#heroKeycap {{
    color: {text};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-bottom-color: {g["shade"]};
    border-radius: 6px;
    padding: 2px 7px;
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 7.5pt;
}}
QLabel#heroHintLabel {{
    color: {muted};
    font-size: 8.25pt;
    padding: 0 1px;
}}
QLabel#heroRecentCaption {{
    color: {muted};
    font-size: 7.25pt;
    font-weight: 600;
}}

/* ---- Chat surface refinements (keeps chat_qss grammar) ----------- */
QFrame#chatHeaderBar {{
    background: transparent;
    border-bottom: 1px solid {g["stroke_soft"]};
}}
QFrame#chatComposer {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-radius: 16px;
}}
QFrame#chatComposer:focus-within {{
    border-color: {accent_55};
    border-top-color: {accent_soft_70};
}}

/* ======================================================
   Aurora Glass — 3D depth pass (bevels, speculars, glow)
   ====================================================== */

/* ---- Activity rail: floating glass column with 3D pills ---- */
QToolBar#navRail {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g["panel_c"]}, stop:0.18 {g["panel_a"]}, stop:0.82 {g["panel_b"]}, stop:1 {accent_12});
    border: none;
    border-right: 1px solid {g["stroke"]};
}}
QFrame#railSeparator {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 transparent, stop:0.5 {g["stroke"]}, stop:1 transparent);
    border: none;
}}
QToolButton#railButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:0.5 transparent, stop:1 {g["glass_b"]});
    border: 1px solid transparent;
    border-top-color: {g["specular"]};
    border-radius: 12px;
}}
QToolButton#railButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_hover"]}, stop:0.55 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-bottom-color: {accent_25};
}}
QToolButton#railButton:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["recess_hi"]}, stop:1 {g["glass_a"]});
    border-top-color: {accent_35};
    padding-top: 1px;
}}
QToolButton#railButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:0.5 {accent_12}, stop:1 {g["glass_b"]});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
    border-bottom-color: {accent_25};
}}
QToolButton#railButton:checked:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_45}, stop:0.55 {accent_25}, stop:1 {g["glass_a"]});
    border-color: {accent_70};
    border-top-color: {g["specular"]};
}}
QLabel#railBadge {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent_soft}, stop:1 {accent_strong_90});
    color: {primary_fg};
    border: 1px solid {g["specular"]};
    border-radius: 8px;
    font-size: 7pt;
    font-weight: 700;
}}

/* ---- Status bar: frosted dock strip with glowing segment pills ---- */
QStatusBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:0.5 {g["panel_b"]}, stop:1 {g["glass_b"]});
    border-top: 1px solid {g["stroke"]};
    color: {muted};
}}
QStatusBar::item {{
    border: none;
}}
QStatusBar QLabel {{
    color: {muted};
    padding: 0 6px;
}}
QStatusBar QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: {muted};
    padding: 0 6px;
    min-height: 18px;
}}
QStatusBar QToolButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    color: {text};
}}
QStatusBar QToolButton:pressed {{
    background: {accent_25};
    border-color: {accent_55};
    color: {text};
}}

/* ---- Editor tabs: 3D lifted active tab with aurora top edge ---- */
QTabBar::tab {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["specular"]};
    border-bottom: none;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    margin-right: 2px;
}}
QTabBar::tab:hover:!selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_hover"]}, stop:1 {g["glass_a"]});
    border-color: {g["stroke"]};
    border-top-color: {g["specular"]};
    color: {text};
}}
QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_25}, stop:0.35 {accent_12}, stop:1 {g["tab_b"]});
    border: 1px solid {accent_45};
    border-top: 2px solid {accent};
    border-bottom: none;
    color: {text};
}}

/* ---- Buttons and inputs: pressed glass with inner shadow ---- */
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:0.55 {g["glass_b"]}, stop:1 {g["glass_a"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-bottom-color: {g["shade"]};
    border-radius: 9px;
}}
QPushButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_hover"]}, stop:1 {g["glass_a"]});
    border-color: {accent_55};
    border-top-color: {g["specular"]};
}}
QPushButton:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["recess_hi"]}, stop:1 {g["recess_mid"]});
    border-color: {accent_45};
    padding-top: 2px;
    padding-bottom: 0px;
}}
QPushButton:disabled {{
    background: {g["recess_mid"]};
    border-color: {g["stroke_soft"]};
    color: {muted};
}}
QPushButton:focus {{
    border: 1px solid {accent_70};
    border-top-color: {accent_soft_70};
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["recess_hi"]}, stop:0.4 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["shade"]};
    border-bottom-color: {g["specular"]};
    border-radius: 9px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["recess_mid"]}, stop:1 {g["glass_a"]});
    border: 1px solid {accent_55};
    border-top-color: {accent_25};
    border-bottom-color: {accent_soft_70};
}}

/* ---- Menus, tooltips and overlays: floating glass slabs ---- */
QMenu {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["popover_a"]}, stop:1 {g["popover_b"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-radius: 12px;
    padding: 6px;
}}
QMenu::item {{
    border-radius: 8px;
    padding: 6px 12px;
}}
QMenu::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_45};
    color: {text};
}}
QMenu::separator {{
    background: {g["stroke_soft"]};
    height: 1px;
    margin: 5px 8px;
}}
QToolTip {{
    background: {g["popover_a"]};
    color: {text};
    border: 1px solid {accent_45};
    border-radius: 8px;
    padding: 4px 8px;
}}
QFrame#paletteSurface, QFrame#switcherSurface {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["popover_a"]}, stop:1 {g["popover_b"]});
    border: 1px solid {g["stroke"]};
    border-top-color: {g["specular"]};
    border-radius: 16px;
}}
QLineEdit#paletteInput {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["recess_hi"]}, stop:1 {g["glass_a"]});
    border: 1px solid {g["stroke_soft"]};
    border-top-color: {g["shade"]};
    border-bottom-color: {g["specular"]};
    border-radius: 11px;
    padding: 8px 12px;
}}
QLineEdit#paletteInput:focus {{
    border: 1px solid {accent_55};
    border-top-color: {accent_25};
    border-bottom-color: {accent_soft_70};
}}

/* ---- Lists and trees: lit hover rows ---- */
QTreeView::item:hover, QListView::item:hover, QListWidget::item:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_25}, stop:1 {g["glass_a"]});
    border-radius: 6px;
}}
QTreeView::item:selected, QListView::item:selected, QListWidget::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_45}, stop:1 {accent_12});
    border: 1px solid {accent_45};
    border-radius: 6px;
    color: {text};
}}

/* ---- Peek Definition card (Alt+F12) -------------------------------- */
QFrame#definitionPeek {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {g["stroke"]};
    border-radius: 14px;
}}
QLabel#definitionPeekTitle {{
    color: {text};
    font-weight: 600;
    font-size: 9pt;
}}
QPlainTextEdit#definitionPeekCode {{
    background: {g["glass_b"]};
    border: 1px solid {g["stroke_soft"]};
    border-radius: 10px;
    color: {text};
    selection-background-color: {accent_soft};
    selection-color: {primary_fg};
    padding: 4px;
    font-family: "JetBrains Mono", "Cascadia Code", monospace;
    font-size: 9pt;
}}
QPushButton#definitionPeekOpen {{
    background: {accent};
    border: 1px solid {accent};
    border-radius: 8px;
    color: {primary_fg};
    padding: 3px 10px;
    font-weight: 600;
}}
QPushButton#definitionPeekOpen:hover {{
    background: {accent_soft};
    border-color: {accent_soft};
}}
QPushButton#definitionPeekClose {{
    background: transparent;
    border: 1px solid transparent;
    color: {muted};
    padding: 3px 6px;
}}
QPushButton#definitionPeekClose:hover {{
    background: {g["glass_hover"]};
    color: {text};
}}
"""


def glass_tokens(theme: str, t: dict[str, Any]) -> dict[str, str]:
    """Expose computed glass tokens (used by tests and painted widgets)."""
    return _glass_tokens(theme, t)
