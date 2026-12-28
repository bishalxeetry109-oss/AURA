"""Sidebar Suite — unified chrome for every sidebar surface and view.

Appended after every other layer so it has the final word. The suite composes
the sidebar into one coherent language across the activity rail, the dock
header, the project selector, the view switcher and every sidebar view
(Explorer, Search, Source Control, Run & Debug, Extensions and Plan), plus the
sidebar controls inside the Settings, History and Models pages.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.metrics import MONO_STACK
from aura.ui.theme.palettes import LIGHT_THEMES


def sidebar_suite_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    accent = str(t.get("accent") or "#6c94f5")
    accent_soft = str(t.get("accent_soft") or accent)
    accent_strong = str(t.get("accent_strong") or accent)
    accent_border = str(t.get("accent_border") or accent)
    text = str(t.get("text") or "#e8e9ee")
    muted = str(t.get("text_muted") or "#989aa3")
    faint = str(t.get("text_faint") or "#82848e")
    sidebar = str(t.get("sidebar") or "#15161a")
    surface = str(t.get("surface") or "#191a1f")
    surface_alt = str(t.get("surface_alt") or "#1f2026")
    surface_hover = str(t.get("surface_hover") or surface_alt)
    border = str(t.get("border") or "#26272d")
    border_subtle = str(t.get("border_subtle") or border)
    border_strong = str(t.get("border_strong") or border)
    primary_fg = "#061018" if theme == "cyber" else "#ffffff"

    accent_12 = _rgba(accent, 0.12)
    accent_25 = _rgba(accent, 0.25)
    accent_35 = _rgba(accent, 0.35)
    accent_50 = _rgba(accent, 0.50)
    accent_65 = _rgba(accent, 0.65)
    accent_soft_60 = _rgba(accent_soft, 0.60)

    if light:
        glass_hi = "rgba(255, 255, 255, 0.96)"
        glass_mid = "rgba(255, 255, 255, 0.66)"
        glass_stroke = "rgba(15, 23, 42, 0.11)"
        glass_stroke_soft = "rgba(15, 23, 42, 0.06)"
        well_hi = "rgba(15, 23, 42, 0.07)"
        well_mid = "rgba(15, 23, 42, 0.03)"
        well_lo = "rgba(255, 255, 255, 0.90)"
        specular = "rgba(255, 255, 255, 1.00)"
        shade = "rgba(15, 23, 42, 0.16)"
    else:
        glass_hi = "rgba(255, 255, 255, 0.085)"
        glass_mid = "rgba(255, 255, 255, 0.028)"
        glass_stroke = "rgba(255, 255, 255, 0.15)"
        glass_stroke_soft = "rgba(255, 255, 255, 0.075)"
        well_hi = "rgba(0, 0, 0, 0.36)"
        well_mid = "rgba(0, 0, 0, 0.16)"
        well_lo = "rgba(255, 255, 255, 0.05)"
        specular = "rgba(255, 255, 255, 0.24)"
        shade = "rgba(0, 0, 0, 0.46)"

    sidebar_grad_a = _rgba(sidebar, 0.97)
    sidebar_grad_b = _rgba(str(t.get("bg_secondary") or t.get("bg") or sidebar), 0.95)

    return f"""
/* ======================================================
   Sidebar Suite 2.0 — one chrome for every sidebar view
   ====================================================== */

/* ---- Activity rail: a lit glass column --------------------------- */
QToolBar#navRail {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {glass_hi}, stop:0.14 {glass_mid}, stop:0.72 {well_mid}, stop:1 {glass_hi});
    border: none;
    border-right: 1px solid {glass_stroke_soft};
    padding: 0;
    spacing: 0;
}}
QToolBar#navRail QToolButton#railButton,
QToolBar#navRail QToolButton#railButton:hover,
QToolBar#navRail QToolButton#railButton:checked,
QToolBar#navRail QToolButton#railButton:pressed {{
    background: transparent;
    border: none;
}}
QFrame#railSeparator {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 transparent, stop:0.5 {glass_stroke}, stop:1 transparent);
    min-height: 1px;
    max-height: 1px;
    margin: 3px 9px;
}}
QLabel#railBadge {{
    background: {accent};
    color: {primary_fg};
    border: 1px solid {specular};
    border-radius: 7px;
    font-size: 7pt;
    font-weight: 700;
    font-family: {MONO_STACK};
}}

/* ---- Dock title strip: the sidebar's spine ----------------------- */
QWidget#dockTitleBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.6 {glass_mid}, stop:1 transparent);
    border-bottom: 1px solid {border_subtle};
    min-height: 34px;
    max-height: 34px;
}}
QLabel#dockTitleLabel {{
    color: {text};
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 1.1px;
    text-transform: uppercase;
    padding-left: 2px;
}}
QToolButton#dockTitleButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 0;
}}
QToolButton#dockTitleButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:1 {glass_mid});
    border: 1px solid {glass_stroke};
    border-top-color: {specular};
}}
QToolButton#dockTitleButton:pressed {{
    background: {well_hi};
}}

/* ---- Explorer shell: solid smoked glass ------------------------- */
QWidget#explorerPanel {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {sidebar_grad_a}, stop:0.55 {sidebar_grad_b}, stop:1 {sidebar_grad_a});
    border: none;
}}
QWidget#explorerPanel QWidget#explorerSection_files,
QWidget#explorerPanel QWidget#explorerSection_search,
QWidget#explorerPanel QWidget#explorerSection_git,
QWidget#explorerPanel QWidget#explorerSection_debug,
QWidget#explorerPanel QWidget#explorerSection_extensions,
QWidget#explorerPanel QWidget#explorerSection_plan {{
    background: transparent;
    border: none;
}}

/* ---- Project selector card (painted slab in explorer_panel) ------ */
QFrame#projectSelector,
QFrame#projectSelector:hover,
QFrame#projectSelector:focus {{
    background: transparent;
    border: none;
}}
QLabel#projectSelectorIcon {{
    color: {accent_soft};
}}
QLabel#projectSelectorTile {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_25};
    border-top-color: {accent_soft_60};
    border-radius: 7px;
}}
QLabel#projectSelectorName {{
    color: {text};
    font-size: 9.5pt;
    font-weight: 700;
    letter-spacing: 0.5px;
}}
QLabel#projectSelectorPath {{
    color: {faint};
    font-size: 7.5pt;
    font-family: {MONO_STACK};
}}

/* ---- View switcher: segmented glass capsule --------------------- */
QWidget#explorerTabRow {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_hi}, stop:0.45 {well_mid}, stop:1 {well_lo});
    border-bottom: 1px solid {border_subtle};
}}
QToolButton#explorerTabButton {{
    background: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 0;
    min-height: 26px;
    max-height: 26px;
}}
QToolButton#explorerTabButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:1 {glass_mid});
    border: 1px solid {glass_stroke};
    border-top-color: {specular};
}}
QToolButton#explorerTabButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_50}, stop:0.55 {accent_25}, stop:1 {accent_12});
    border: 1px solid {accent_50};
    border-top-color: {accent_soft_60};
}}
QToolButton#explorerTabButton:pressed {{
    background: {well_hi};
    border-color: {shade};
}}

/* ---- Shared sidebar section headers ----------------------------- */
QToolButton#openEditorsHeader,
QToolButton#outlineHeader,
QToolButton#timelineHeader,
QToolButton#explorerSectionHeader,
QToolButton#gitHistoryHeader {{
    background: transparent;
    color: {faint};
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 2px 6px;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.8px;
    text-transform: uppercase;
}}
QToolButton#openEditorsHeader:hover,
QToolButton#outlineHeader:hover,
QToolButton#timelineHeader:hover,
QToolButton#explorerSectionHeader:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {glass_hi}, stop:1 transparent);
    border: 1px solid {glass_stroke_soft};
    color: {text};
}}
QLabel#openEditorsCount,
QLabel#outlineCount,
QLabel#timelineCount {{
    background: {surface_alt};
    color: {faint};
    border: 1px solid {border_subtle};
    border-radius: 8px;
    padding: 0 6px;
    font-size: 7pt;
    font-weight: 700;
    font-family: {MONO_STACK};
}}

/* ---- Sidebar inputs: recessed wells with a focus halo ------------ */
QLineEdit#searchBar,
QLineEdit#searchFilterInput,
QLineEdit#extensionSearchInput,
QLineEdit#outlineFilter,
QLineEdit#explorerFilterInput,
QLineEdit#gitCommitInput,
QLineEdit#gitNewBranchInput,
QLineEdit#debugWatchInput,
QLineEdit#historySearch,
QLineEdit#settingsSearch {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_hi}, stop:0.4 {well_mid}, stop:1 {well_lo});
    color: {text};
    border: 1px solid {glass_stroke_soft};
    border-top-color: {shade};
    border-bottom-color: {specular};
    border-radius: 9px;
    padding: 5px 9px;
    selection-background-color: {accent_65};
    selection-color: {primary_fg};
}}
QLineEdit#searchBar:hover,
QLineEdit#searchFilterInput:hover,
QLineEdit#extensionSearchInput:hover,
QLineEdit#outlineFilter:hover,
QLineEdit#explorerFilterInput:hover,
QLineEdit#gitCommitInput:hover,
QLineEdit#gitNewBranchInput:hover,
QLineEdit#debugWatchInput:hover,
QLineEdit#historySearch:hover,
QLineEdit#settingsSearch:hover {{
    border: 1px solid {glass_stroke};
    border-top-color: {shade};
    border-bottom-color: {specular};
}}
QLineEdit#searchBar:focus,
QLineEdit#searchFilterInput:focus,
QLineEdit#extensionSearchInput:focus,
QLineEdit#outlineFilter:focus,
QLineEdit#explorerFilterInput:focus,
QLineEdit#gitCommitInput:focus,
QLineEdit#gitNewBranchInput:focus,
QLineEdit#debugWatchInput:focus,
QLineEdit#historySearch:focus,
QLineEdit#settingsSearch:focus {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_mid}, stop:1 {glass_mid});
    border: 1px solid {accent_65};
    border-top-color: {accent_25};
    border-bottom-color: {accent_soft_60};
}}

/* ---- Search view: query header, option chips, results ----------- */
QWidget#searchPanelBody,
QFrame#searchPanelHeader {{
    background: transparent;
    border: none;
}}
QToolButton#searchOptionButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.55 {glass_mid}, stop:1 {well_mid});
    color: {muted};
    border: 1px solid {glass_stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 7px;
    min-width: 24px;
    min-height: 22px;
    padding: 2px 6px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    font-weight: 600;
}}
QToolButton#searchOptionButton:hover {{
    color: {text};
    border: 1px solid {glass_stroke};
    border-top-color: {specular};
    border-bottom-color: {shade};
}}
QToolButton#searchOptionButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_50}, stop:0.5 {accent_25}, stop:1 {accent_12});
    color: {accent_soft};
    border: 1px solid {accent_50};
    border-top-color: {accent_soft_60};
    border-bottom-color: {accent_25};
}}
QToolButton#searchOptionButton[primary="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:0.55 {accent}, stop:1 {accent_strong});
    color: {primary_fg};
    border: 1px solid {accent_border};
    border-top-color: {accent_soft_60};
    border-radius: 9px;
    padding: 3px 12px;
    font-weight: 700;
}}
QToolButton#searchOptionButton[primary="true"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:1 {accent});
}}
QLabel#searchStatus {{
    color: {faint};
    padding: 2px 12px;
    font-size: 8pt;
    font-weight: 600;
}}
QLabel#searchStatus[state="active"], QLabel#searchStatus[state="done"] {{
    color: {accent_soft};
}}
QLabel#searchStatus[state="error"] {{
    color: {str(t.get("error") or "#df556b")};
}}

/* ---- Source control view: commit card + action chips ------------ */
QWidget#gitBranchRow,
QWidget#gitBranchToolsRow,
QWidget#gitHistoryHeader {{
    background: transparent;
}}
QWidget#gitCommitBox {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_hi}, stop:0.4 {well_mid}, stop:1 {well_lo});
    border: 1px solid {glass_stroke_soft};
    border-top-color: {shade};
    border-bottom-color: {specular};
    border-radius: 11px;
}}
QWidget#gitCommitBox QLineEdit#gitCommitInput {{
    background: transparent;
    border: none;
}}
QPushButton#gitCommitButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:0.55 {accent}, stop:1 {accent_strong});
    color: {primary_fg};
    border: 1px solid {accent_border};
    border-top-color: {accent_soft_60};
    border-bottom-color: {shade};
    border-radius: 9px;
    padding: 7px 14px;
    font-size: 9pt;
    font-weight: 700;
}}
QPushButton#gitCommitButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:1 {accent});
}}
QPushButton#gitCommitButton:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_strong}, stop:1 {accent});
    padding-top: 8px;
    padding-bottom: 6px;
}}
QToolButton#gitCommitMenuButton {{
    background: {surface_alt};
    color: {text};
    border: 1px solid {glass_stroke_soft};
    border-radius: 9px;
    padding: 4px 8px;
}}
QToolButton#gitCommitMenuButton:hover {{
    background: {surface_hover};
    border-color: {glass_stroke};
}}
QLabel#gitStatusLine {{
    color: {faint};
    font-size: 8pt;
    padding: 2px 10px 4px 10px;
}}
QPlainTextEdit#gitDiffView {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_hi}, stop:0.5 {well_mid}, stop:1 {well_lo});
    border: 1px solid {glass_stroke_soft};
    border-radius: 10px;
    color: {text};
    padding: 6px;
}}
QPlainTextEdit#gitDiffView:focus {{
    border-color: {accent_50};
}}

/* ---- Compact ghost action buttons (git tools, plan, models) ---- */
QPushButton#compactButton,
QToolButton#compactButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.55 {glass_mid}, stop:1 {well_mid});
    color: {muted};
    border: 1px solid {glass_stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 7px;
    padding: 4px 9px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QPushButton#compactButton:hover,
QToolButton#compactButton:hover {{
    color: {text};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:1 {glass_mid});
    border: 1px solid {glass_stroke};
    border-top-color: {specular};
    border-bottom-color: {shade};
}}
QPushButton#compactButton:pressed,
QToolButton#compactButton:pressed {{
    background: {well_hi};
    border-color: {shade};
}}
QPushButton#compactButton:disabled,
QToolButton#compactButton:disabled {{
    color: {faint};
    background: transparent;
    border-color: {border_subtle};
}}
QPushButton#compactButton[primary="true"],
QToolButton#compactButton[primary="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:0.55 {accent}, stop:1 {accent_strong});
    color: {primary_fg};
    border: 1px solid {accent_border};
    border-top-color: {accent_soft_60};
    border-bottom-color: {shade};
    font-weight: 700;
}}
QPushButton#compactButton[primary="true"]:hover,
QToolButton#compactButton[primary="true"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:1 {accent});
    border-color: {accent_soft};
    color: {primary_fg};
}}
QPushButton#compactButton[danger="true"],
QToolButton#compactButton[danger="true"] {{
    background: {str(t.get("error_soft") or "rgba(255, 100, 124, 0.14)")};
    color: {str(t.get("error") or "#ff647c")};
    border: 1px solid {str(t.get("error_border") or border)};
}}
QPushButton#compactButton[danger="true"]:hover,
QToolButton#compactButton[danger="true"]:hover {{
    background: {str(t.get("error") or "#ff647c")};
    color: {primary_fg};
}}

/* ---- Shared combo boxes inside sidebars ------------------------- */
QWidget#explorerPanel QComboBox#flatCombo,
QWidget#explorerPanel QComboBox#runConfigCombo {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.55 {glass_mid}, stop:1 {well_mid});
    color: {text};
    border: 1px solid {glass_stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 8px;
    padding: 4px 9px;
    min-height: 22px;
}}
QWidget#explorerPanel QComboBox#flatCombo:hover,
QWidget#explorerPanel QComboBox#runConfigCombo:hover {{
    border-color: {glass_stroke};
}}
QWidget#explorerPanel QComboBox#flatCombo:focus,
QWidget#explorerPanel QComboBox#runConfigCombo:focus {{
    border-color: {accent_65};
}}
QWidget#explorerPanel QComboBox::drop-down {{
    border: none;
    width: 18px;
}}
QWidget#explorerPanel QComboBox QAbstractItemView {{
    background: {surface};
    color: {text};
    border: 1px solid {border_strong};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {accent_35};
    outline: none;
}}

/* ---- Run & Debug view ------------------------------------------- */
QWidget#runDebugPanel,
QWidget#runDebugToolbar,
QWidget#debugSection,
QWidget#debugSectionHeaderRow {{
    background: transparent;
    border: none;
}}
QLabel#debugStatus {{
    color: {faint};
    font-size: 8pt;
    padding: 2px 10px;
}}
QToolButton#debugStepButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:1 {glass_mid});
    border: 1px solid {glass_stroke_soft};
    border-radius: 7px;
}}
QToolButton#debugStepButton:hover {{
    border-color: {glass_stroke};
    background: {surface_hover};
}}

/* ---- Extensions view: catalog cards ----------------------------- */
QWidget#extensionsView,
QWidget#extensionsToolbar,
QWidget#extensionsContainer,
QScrollArea#extensionsScroll {{
    background: transparent;
    border: none;
}}
QLabel#extensionsCount {{
    color: {faint};
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.8px;
    text-transform: uppercase;
    padding: 2px 12px 4px 12px;
}}
QToolButton#extensionsRefreshButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
}}
QToolButton#extensionsRefreshButton:hover {{
    background: {surface_hover};
    border-color: {glass_stroke_soft};
}}
QFrame#extensionCard {{
    background: transparent;
    border: none;
}}
QLabel#extensionIcon {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_25};
    border-radius: 7px;
    padding: 4px;
    color: {accent_soft};
}}
QLabel#extensionName {{
    color: {text};
    font-size: 9.5pt;
    font-weight: 600;
}}
QLabel#extensionDescription {{
    color: {muted};
    font-size: 8pt;
}}
QLabel#extensionBadge {{
    background: {surface_alt};
    color: {faint};
    border: 1px solid {border_subtle};
    border-radius: 8px;
    padding: 1px 6px;
    font-size: 7pt;
    font-weight: 700;
    letter-spacing: 0.4px;
}}
QLabel#extensionBadge[disabled="true"] {{
    color: {str(t.get("error") or "#df556b")};
    border-color: {str(t.get("error_border") or border)};
}}
QToolButton#extensionAction {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.55 {glass_mid}, stop:1 {well_mid});
    color: {text};
    border: 1px solid {glass_stroke};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 8pt;
    font-weight: 600;
}}
QToolButton#extensionAction:hover {{
    background: {surface_hover};
    border-color: {glass_stroke};
}}
QToolButton#extensionAction[primary="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:0.55 {accent}, stop:1 {accent_strong});
    color: {primary_fg};
    border: 1px solid {accent_border};
    border-top-color: {accent_soft_60};
    font-weight: 700;
}}
QToolButton#extensionAction[primary="true"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:1 {accent});
}}
QLabel#extensionsEmpty {{
    color: {faint};
    font-size: 9pt;
    padding: 18px;
}}

/* ---- Plan view (left sidebar) ----------------------------------- */
QWidget#sidebarPlanPanel {{
    background: transparent;
    border: none;
}}
QWidget#sidebarPlanHeader {{
    background: transparent;
    border: none;
    padding: 2px 4px 0 4px;
}}
QLabel#sidebarPlanTitle {{
    color: {text};
    font-size: 11pt;
    font-weight: 700;
    letter-spacing: 0.2px;
}}
QLabel#sidebarPlanProgress {{
    color: {accent_soft};
    background: {accent_12};
    border: 1px solid {accent_25};
    border-radius: 8px;
    padding: 1px 7px;
    font-size: 7.5pt;
    font-weight: 700;
    font-family: {MONO_STACK};
}}
QLabel#sidebarPlanEmptyIcon {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_35};
    border-top-color: {accent_soft_60};
    border-radius: 14px;
}}
QLabel#sidebarPlanEmpty {{
    padding-top: 4px;
}}
QLabel#sidebarPlanEmpty {{
    color: {faint};
    font-size: 9pt;
    padding: 20px 14px;
}}
QFrame#sidebarPlanStepRow {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.55 {glass_mid}, stop:1 {well_mid});
    border: 1px solid {glass_stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 10px;
}}
QFrame#sidebarPlanStepRow[state="in_progress"],
QFrame#sidebarPlanStepRow[state="running"] {{
    border-color: {accent_50};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_25}, stop:1 {accent_12});
}}
QFrame#sidebarPlanStepRow[state="completed"],
QFrame#sidebarPlanStepRow[state="done"] {{
    border-color: {_rgba(str(t.get("success") or "#35d39a"), 0.45)};
    background: {_rgba(str(t.get("success") or "#35d39a"), 0.08)};
}}
QProgressBar#sidebarPlanBar {{
    background: {well_hi};
    border: none;
    border-radius: 3px;
    margin: 2px 12px 6px 12px;
    max-height: 4px;
}}
QProgressBar#sidebarPlanBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_strong}, stop:1 {accent_soft});
    border-radius: 3px;
}}

/* ---- Open editors / outline / timeline rows -------------------- */
QListWidget#openEditorsList {{
    background: transparent;
    border: none;
}}
QLabel#openEditorName {{
    color: {text};
    font-size: 8.75pt;
}}
QLabel#openEditorDirty {{
    color: {accent_soft};
}}
QListWidget#outlineList {{
    background: transparent;
    border: none;
}}

/* ---- Settings category rail ------------------------------------ */
QListWidget#settingsNavigation {{
    background: transparent;
    border: none;
    outline: none;
    padding: 0;
}}
QListWidget#settingsNavigation::item,
QListWidget#settingsNavigation::item:selected,
QListWidget#settingsNavigation::item:hover {{
    background: transparent;
    border: none;
    padding: 0;
}}

/* ---- History & models page controls ---------------------------- */
QPushButton#historyToolButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.55 {glass_mid}, stop:1 {well_mid});
    color: {text};
    border: 1px solid {glass_stroke};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 9px;
    padding: 6px 13px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QPushButton#historyToolButton:hover {{
    background: {surface_hover};
    border-color: {accent_50};
}}
QToolButton#historyFilterButton {{
    background: transparent;
    color: {muted};
    border: 1px solid {glass_stroke_soft};
    border-radius: 9px;
    padding: 5px 14px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QToolButton#historyFilterButton:hover {{
    background: {surface_hover};
    color: {text};
}}
QToolButton#historyFilterButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_50}, stop:1 {accent_12});
    color: {accent_soft};
    border-color: {accent_50};
}}

/* ---- Agent dock header: glass bar matching the sidebar spine ----- */
QFrame#chatHeaderBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.6 {glass_mid}, stop:1 transparent);
    border: none;
    border-bottom: 1px solid {border_subtle};
}}
QLabel#chatHeaderTitle {{
    color: {text};
    font-size: 10.5pt;
    font-weight: 700;
}}
QLabel#chatHeaderMode {{
    color: {accent_soft};
    background: {accent_12};
    border: 1px solid {accent_25};
    border-radius: 8px;
    padding: 1px 8px;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.6px;
    text-transform: uppercase;
}}
QToolButton#kali-strip-btn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
}}
QToolButton#kali-strip-btn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:1 {glass_mid});
    border: 1px solid {glass_stroke};
    border-top-color: {specular};
    color: {text};
}}
QToolButton#kali-strip-btn:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_50};
    color: {accent_soft};
}}

/* ---- Agent dock rail (sessions / plan) -------------------------- */
QLabel#sessionsHeader {{
    color: {text};
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 1px;
    text-transform: uppercase;
}}
QLabel#sessionsCount {{
    background: {surface_alt};
    color: {muted};
    border: 1px solid {border_subtle};
    border-radius: 8px;
    padding: 0 6px;
    font-size: 7pt;
    font-weight: 700;
    font-family: {MONO_STACK};
}}
QLabel#sessionsEmptyIcon {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_35};
    border-radius: 14px;
}}
QLabel#sessionsEmptyLabel {{
    color: {text};
    font-size: 10pt;
    font-weight: 600;
}}
QLabel#sessionsFooterLabel {{
    color: {faint};
    font-size: 7.25pt;
}}
QLabel#sessionsVersion {{
    color: {faint};
    font-size: 7pt;
    font-family: {MONO_STACK};
}}

QLabel#planRailTitle {{
    color: {text};
    font-size: 11pt;
    font-weight: 700;
    letter-spacing: 0.2px;
}}
QLabel#planRailProgress {{
    color: {accent_soft};
    background: {accent_12};
    border: 1px solid {accent_25};
    border-radius: 8px;
    padding: 1px 7px;
    font-size: 7.5pt;
    font-weight: 700;
    font-family: {MONO_STACK};
}}
QFrame#planStepRow {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.55 {glass_mid}, stop:1 {well_mid});
    border: 1px solid {glass_stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 10px;
}}
QFrame#planStepRow[state="completed"], QFrame#planStepRow[state="done"] {{
    border-color: {_rgba(str(t.get("success") or "#35d39a"), 0.45)};
    background: {_rgba(str(t.get("success") or "#35d39a"), 0.08)};
}}
QFrame#planStepRow[state="in_progress"], QFrame#planStepRow[state="running"] {{
    border-color: {accent_50};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_25}, stop:1 {accent_12});
}}
QLabel#planStepNum {{
    color: {muted};
    font-size: 8pt;
    font-weight: 700;
    font-family: {MONO_STACK};
}}
QLabel#planStepText {{
    color: {text};
    font-size: 9pt;
}}

/* ---- Explorer empty state --------------------------------------- */
QFrame#explorerEmpty {{
    background: transparent;
    border: none;
}}
QLabel#explorerEmptyIcon {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_35};
    border-top-color: {accent_soft_60};
    border-radius: 15px;
}}
QLabel#explorerEmptyTitle {{
    color: {text};
    font-size: 12pt;
    font-weight: 600;
}}
QLabel#explorerEmptyHint {{
    color: {muted};
    font-size: 8.5pt;
}}
QPushButton#explorerEmptyButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.55 {glass_mid}, stop:1 {well_mid});
    color: {text};
    border: 1px solid {glass_stroke};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 9px;
    padding: 6px 14px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 120px;
}}
QPushButton#explorerEmptyButton:hover {{
    background: {surface_hover};
    border-color: {accent_50};
}}
QPushButton#explorerEmptyButton[primary="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:0.55 {accent}, stop:1 {accent_strong});
    color: {primary_fg};
    border: 1px solid {accent_border};
    border-top-color: {accent_soft_60};
    font-weight: 700;
}}
QPushButton#explorerEmptyButton[secondary="true"] {{
    background: transparent;
}}

/* ---- Bottom panel: Output / Problems / Terminal chrome ---------- */
QWidget#outputToolbar,
QWidget#problemsToolbar {{
    background: transparent;
    border: none;
}}
QLineEdit#outputFilterInput,
QLineEdit#problemsFilterInput {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_hi}, stop:0.4 {well_mid}, stop:1 {well_lo});
    color: {text};
    border: 1px solid {glass_stroke_soft};
    border-top-color: {shade};
    border-bottom-color: {specular};
    border-radius: 8px;
    padding: 4px 9px;
}}
QLineEdit#outputFilterInput:focus,
QLineEdit#problemsFilterInput:focus {{
    border-color: {accent_65};
}}
QToolButton#outputToolButton,
QToolButton#problemsSeverityButton {{
    background: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 600;
}}
QToolButton#outputToolButton:hover,
QToolButton#problemsSeverityButton:hover {{
    background: {surface_hover};
    border-color: {glass_stroke_soft};
    color: {text};
}}
QToolButton#outputToolButton:checked,
QToolButton#problemsSeverityButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_50}, stop:1 {accent_12});
    color: {accent_soft};
    border: 1px solid {accent_50};
}}
QTabWidget#outputChannels {{
    background: transparent;
    border: none;
}}
QTabWidget#outputChannels::pane {{
    background: transparent;
    border: none;
    border-top: 1px solid {border_subtle};
}}
QTabWidget#outputChannels QTabBar {{
    background: transparent;
}}
QTabWidget#outputChannels QTabBar::tab {{
    background: transparent;
    color: {faint};
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 3px 11px;
    margin: 4px 3px 4px 8px;
    font-size: 8pt;
    font-weight: 600;
}}
QTabWidget#outputChannels QTabBar::tab:hover:!selected {{
    background: {surface_hover};
    color: {text};
}}
QTabWidget#outputChannels QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    color: {accent_soft};
    border: 1px solid {accent_35};
}}
QPlainTextEdit#outputLog {{
    background: transparent;
    border: none;
    color: {text};
    padding: 6px 10px;
}}
QWidget#panelToolbar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.55 {glass_mid}, stop:1 transparent);
    border-bottom: 1px solid {border_subtle};
}}
QLabel#panelTitle {{
    color: {faint};
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.8px;
    text-transform: uppercase;
}}
QTabWidget#terminalTabs {{
    background: transparent;
}}
QTabWidget#terminalTabs QTabBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.5 {glass_mid}, stop:1 transparent);
    border-bottom: 1px solid {border_subtle};
    qproperty-drawBase: 0;
}}
QTabWidget#terminalTabs QTabBar::tab {{
    background: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 4px 12px;
    margin: 4px 3px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QTabWidget#terminalTabs QTabBar::tab:hover:!selected {{
    background: {surface_hover};
    color: {text};
}}
QTabWidget#terminalTabs QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    color: {accent_soft};
    border: 1px solid {accent_35};
}}
QWidget#terminalTabCorner {{
    background: transparent;
}}
QToolButton#terminalToolButton {{
    background: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-radius: 7px;
}}
QToolButton#terminalToolButton:hover {{
    background: {surface_hover};
    border-color: {glass_stroke_soft};
    color: {text};
}}
QWidget#terminalInputRow {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.6 {glass_mid}, stop:1 {well_mid});
    border-top: 1px solid {border_subtle};
}}
QLabel#terminalPrompt {{
    color: {accent_soft};
}}
QLineEdit#terminalInput {{
    color: {text};
}}
QLabel#terminalCwd {{
    color: {faint};
}}

/* ---- Project Intelligence page: controls card + inspector ------- */
QFrame#intelToolbar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.5 {glass_mid}, stop:1 {well_mid});
    border: 1px solid {glass_stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 12px;
}}
QLabel#intelControlLabel {{
    color: {faint};
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.8px;
    text-transform: uppercase;
    padding: 0 2px;
}}
QFrame#intelToolbar QComboBox {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_hi}, stop:0.4 {well_mid}, stop:1 {well_lo});
    color: {text};
    border: 1px solid {glass_stroke_soft};
    border-top-color: {shade};
    border-bottom-color: {specular};
    border-radius: 8px;
    padding: 4px 9px;
    min-height: 22px;
}}
QFrame#intelToolbar QComboBox:hover {{
    border-color: {glass_stroke};
}}
QFrame#intelToolbar QComboBox:focus {{
    border-color: {accent_65};
}}
QLineEdit#intelFilterInput {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {well_hi}, stop:0.4 {well_mid}, stop:1 {well_lo});
    color: {text};
    border: 1px solid {glass_stroke_soft};
    border-top-color: {shade};
    border-bottom-color: {specular};
    border-radius: 8px;
    padding: 5px 9px;
}}
QLineEdit#intelFilterInput:focus {{
    border-color: {accent_65};
}}
QSlider#intelSlider::groove:horizontal {{
    height: 4px;
    background: {well_hi};
    border-radius: 2px;
}}
QSlider#intelSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_strong}, stop:1 {accent_soft});
    border-radius: 2px;
}}
QSlider#intelSlider::handle:horizontal {{
    width: 12px;
    margin: -5px 0;
    border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_soft}, stop:1 {accent});
    border: 1px solid {accent_border};
}}
QFrame#intelInspector {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {glass_hi}, stop:0.5 {glass_mid}, stop:1 {well_mid});
    border: 1px solid {glass_stroke_soft};
    border-top-color: {specular};
    border-bottom-color: {shade};
    border-radius: 12px;
}}
QLabel#taskTitleLabel {{
    color: {text};
    font-size: 10.5pt;
    font-weight: 700;
}}

/* ---- Models page: calmer card typography ------------------------ */
QWidget#modelsBody QLabel#mutedLabel {{
    color: {muted};
    font-size: 8.75pt;
}}
QWidget#modelsBody QListWidget::item {{
    border-radius: 8px;
    padding: 4px 6px;
}}
QWidget#modelsBody QListWidget::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_50};
}}

/* ---- Keyboard focus rings across the suite ---------------------- */
QToolButton#explorerTabButton:focus,
QToolButton#searchOptionButton:focus,
QToolButton#extensionAction:focus,
QToolButton#outputToolButton:focus,
QToolButton#problemsSeverityButton:focus,
QToolButton#terminalToolButton:focus,
QToolButton#sessionsFilterButton:focus,
QToolButton#historyFilterButton:focus,
QPushButton#compactButton:focus,
QToolButton#compactButton:focus,
QPushButton#gitCommitButton:focus,
QPushButton#explorerEmptyButton:focus {{
    border: 1px solid {accent_65};
}}
QToolButton#explorerTabButton:focus {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_25}, stop:1 {accent_12});
}}
QPushButton#gitCommitButton:focus {{
    border: 2px solid {accent_soft};
}}
QPushButton#sessionsEmptyAction:focus {{
    border: 1px solid {accent_soft};
}}

/* ---- Status bar: tight, legible, never clipped ----------------- */
QStatusBar {{
    padding: 0 4px;
}}
QStatusBar QLabel#usageIndicator,
QStatusBar QLabel#costIndicator,
QStatusBar QLabel#modelIndicator,
QStatusBar QLabel#projectIndicator,
QStatusBar QLabel#indexIndicator,
QStatusBar QLabel#agentIndicator {{
    padding: 0 5px;
}}
QToolButton#notificationButton {{
    padding: 0 5px;
}}

/* ---- Command palette: framed glass sheet ----------------------- */
QFrame#paletteSurface {{
    border: 1px solid {glass_stroke};
    border-top-color: {accent_soft_60};
    border-radius: 14px;
}}
QFrame#paletteDivider {{
    background: {glass_stroke_soft};
    border: none;
    margin: 0 10px;
}}
QWidget#paletteInputRow {{
    padding: 6px 10px 6px 14px;
}}
QLabel#palettePrefix {{
    color: {accent_soft};
    font-size: 10.5pt;
    font-weight: 700;
    padding-right: 2px;
}}
QLineEdit#paletteInput {{
    border: none;
    background: transparent;
    padding: 6px 2px;
    font-size: 11pt;
}}
QLabel#paletteHint {{
    color: {muted};
    font-size: 8.25pt;
    letter-spacing: 0.2px;
    padding: 5px 2px;
}}
"""
