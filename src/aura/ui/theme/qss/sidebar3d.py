"""Premium 3D sidebar layer — sculpted rail, raised cards, lit tree rows.

Appended after the glass layers so it has the final word on sidebar chrome.
The rail tiles, session cards and project selector are hand-painted (see
``widgets/sidebar_3d.py``); this layer styles the widgets around them with the
same raised-glass grammar: top specular lip, shaded bottom bevel, accent halo
on the active item and a recessed well for inputs.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.palettes import LIGHT_THEMES


def sidebar_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    sidebar_bg = _rgba(str(t.get("sidebar") or "#15161a"), 0.96)
    accent = str(t.get("accent") or "#6c94f5")
    accent_soft = str(t.get("accent_soft") or accent)
    accent_strong = str(t.get("accent_strong") or accent)
    text = str(t.get("text") or "#e8e9ee")
    muted = str(t.get("text_muted") or "#989aa3")
    faint = str(t.get("text_faint") or "#82848e")
    primary_fg = "#061018" if theme == "cyber" else "#ffffff"

    accent_12 = _rgba(accent, 0.12)
    accent_20 = _rgba(accent, 0.20)
    accent_25 = _rgba(accent, 0.25)
    accent_35 = _rgba(accent, 0.35)
    accent_45 = _rgba(accent, 0.45)
    accent_55 = _rgba(accent, 0.55)
    accent_70 = _rgba(accent, 0.70)
    accent_soft_70 = _rgba(accent_soft, 0.70)
    accent_strong_90 = _rgba(accent_strong, 0.90)

    if light:
        g_a = "rgba(255, 255, 255, 0.94)"
        g_b = "rgba(255, 255, 255, 0.62)"
        g_hover = "rgba(255, 255, 255, 0.99)"
        g_stroke = "rgba(15, 23, 42, 0.12)"
        g_stroke_soft = "rgba(15, 23, 42, 0.07)"
        g_spec = "rgba(255, 255, 255, 1.00)"
        g_shade = "rgba(15, 23, 42, 0.13)"
        recess_hi = "rgba(15, 23, 42, 0.08)"
        recess_mid = "rgba(15, 23, 42, 0.035)"
        recess_lo = "rgba(255, 255, 255, 0.88)"
    else:
        g_a = "rgba(255, 255, 255, 0.10)"
        g_b = "rgba(255, 255, 255, 0.035)"
        g_hover = "rgba(255, 255, 255, 0.16)"
        g_stroke = "rgba(255, 255, 255, 0.18)"
        g_stroke_soft = "rgba(255, 255, 255, 0.09)"
        g_spec = "rgba(255, 255, 255, 0.28)"
        g_shade = "rgba(0, 0, 0, 0.42)"
        recess_hi = "rgba(0, 0, 0, 0.34)"
        recess_mid = "rgba(0, 0, 0, 0.16)"
        recess_lo = "rgba(255, 255, 255, 0.055)"

    return f"""
/* ======================================================
   Premium 3D sidebar — sculpted rail, raised cards, lit rows
   ====================================================== */
QToolBar#navRail {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g_a}, stop:0.22 {g_b}, stop:0.82 {recess_mid}, stop:1 {g_a});
    border: none;
    border-right: 1px solid {g_stroke};
}}
QFrame#railSeparator {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 transparent, stop:0.35 {g_spec}, stop:0.65 {g_spec}, stop:1 transparent);
    border: none;
    min-height: 1px;
    max-height: 1px;
}}

/* ---- Explorer view switcher: raised glass pills ------------------- */
QToolButton#explorerTabButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:0.55 {g_b}, stop:1 {recess_mid});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    border-radius: 9px;
    padding: 5px 8px;
}}
QToolButton#explorerTabButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_hover}, stop:1 {g_b});
    border: 1px solid {g_stroke};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
}}
QToolButton#explorerTabButton:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {recess_hi}, stop:1 {recess_mid});
    border-top-color: {g_shade};
    border-bottom-color: {g_spec};
    padding-top: 6px;
    padding-bottom: 4px;
}}
QToolButton#explorerTabButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_45}, stop:0.55 {accent_20}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
    border-bottom-color: {accent_25};
}}

/* ---- Project selector: painted 3D slab in explorer_panel ---------- */
QFrame#projectSelector,
QFrame#projectSelector:hover,
QFrame#projectSelector:focus {{
    background: transparent;
    border: none;
}}

/* ---- Explorer tree: floating rounded rows ------------------------ */
QTreeView#explorerTree {{
    background: transparent;
    border: none;
    outline: 0;
}}
QTreeView#explorerTree::item {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 4px 7px;
    margin: 1px 5px;
    color: {muted};
}}
QTreeView#explorerTree::item:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {g_hover}, stop:1 {g_a});
    border: 1px solid {g_stroke};
    color: {text};
}}
QTreeView#explorerTree::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent_45}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    color: {text};
}}
QListWidget#openEditorsList,
QTreeView#outlineList,
QTreeView#searchResultsTree {{
    background: transparent;
    border: none;
    outline: 0;
}}
QWidget#openEditorRow,
QWidget#openEditorRow[active="true"] {{
    background: transparent;
    border: none;
}}
QListWidget#openEditorsList::item,
QListWidget#openEditorsList::item:selected,
QListWidget#openEditorsList::item:hover {{
    background: transparent;
    border: none;
}}
QListWidget#outlineList::item,
QTreeView#searchResultsTree::item {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 3px 6px;
    margin: 1px 4px;
    color: {muted};
}}
QListWidget#outlineList::item:hover,
QTreeView#searchResultsTree::item:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {g_hover}, stop:1 {g_a});
    border: 1px solid {g_stroke};
    color: {text};
}}
QListWidget#outlineList::item:selected,
QTreeView#searchResultsTree::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent_45}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    color: {text};
}}

/* ---- Explorer action buttons: glazed tool tiles ------------------ */
QToolButton#explorerActionButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 3px;
}}
QToolButton#explorerActionButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_hover}, stop:1 {g_b});
    border: 1px solid {g_stroke};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
}}
QToolButton#explorerActionButton:pressed {{
    background: {recess_hi};
    border-color: {g_shade};
}}
QToolButton#explorerSectionHeader,
QToolButton#openEditorsHeader,
QToolButton#outlineHeader {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 2px 4px;
    color: {muted};
    font-weight: 600;
}}
QToolButton#explorerSectionHeader:hover,
QToolButton#openEditorsHeader:hover,
QToolButton#outlineHeader:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g_a}, stop:1 transparent);
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    color: {text};
}}

/* ---- Sidebar inputs: recessed glass wells ------------------------ */
QLineEdit#explorerFilterInput,
QLineEdit#outlineFilter,
QLineEdit#sessionsSearch,
QLineEdit#searchBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {recess_hi}, stop:0.35 {recess_mid}, stop:1 {recess_lo});
    color: {text};
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_shade};
    border-bottom-color: {g_spec};
    border-radius: 8px;
    padding: 4px 9px;
}}
QLineEdit#explorerFilterInput:hover,
QLineEdit#outlineFilter:hover,
QLineEdit#sessionsSearch:hover,
QLineEdit#searchBar:hover {{
    border-color: {g_stroke};
    border-top-color: {g_shade};
    border-bottom-color: {g_spec};
}}
QLineEdit#explorerFilterInput:focus,
QLineEdit#outlineFilter:focus,
QLineEdit#sessionsSearch:focus,
QLineEdit#searchBar:focus {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {recess_mid}, stop:1 {g_a});
    border: 1px solid {accent_55};
    border-top-color: {accent_25};
    border-bottom-color: {accent_soft_70};
}}

/* ---- Session groups: collapsible headers with a chevron ---------- */
QScrollArea#sessionsScroll,
QWidget#sessionsScrollContent,
QWidget#sessionsGroupBody {{
    background: transparent;
    border: none;
}}
QWidget#sessionsStickyHeader {{
    background: {sidebar_bg};
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {accent_25};
    border-radius: 8px;
}}
QWidget#sessionsGroupHeader {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
}}
QWidget#sessionsGroupHeader:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g_a}, stop:1 transparent);
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
}}
QWidget#sessionsGroupHeader:focus {{
    border: 1px solid {accent_55};
}}
QLabel#sessionsGroupChevron {{
    color: {muted};
    font-size: 8pt;
    padding: 0;
}}
QWidget#sessionsGroupHeader:hover QLabel#sessionsGroupChevron {{
    color: {accent_soft};
}}
QLabel#sessionsGroupCount {{
    color: {faint};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:1 {g_b});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-radius: 8px;
    padding: 0 5px;
    font-size: 7.5pt;
    font-weight: 600;
    min-height: 14px;
}}

/* ---- Session cards: painted depth in sessions_sidebar ------------ */
QWidget#sessionRow,
QWidget#sessionRow[hovered="true"],
QWidget#sessionRow[active="true"] {{
    background: transparent;
    border: none;
}}
QFrame#sessionAccent,
QWidget#sessionRow[active="true"] QFrame#sessionAccent {{
    background: transparent;
    border: none;
}}
QPushButton#sessionsNewButton {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent_soft}, stop:0.45 {accent}, stop:1 {accent_strong});
    color: {primary_fg};
    border: 1px solid {accent_strong_90};
    border-top-color: {accent_soft};
    border-bottom-color: {g_shade};
    border-radius: 9px;
    padding: 6px 10px;
    text-align: left;
    font-size: 8.75pt;
    font-weight: 700;
}}
QPushButton#sessionsNewButton:hover:!disabled {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent_soft}, stop:0.5 {accent}, stop:1 {accent});
    border: 1px solid {accent_soft};
    border-bottom-color: {g_shade};
}}
QPushButton#sessionsNewButton:pressed:!disabled {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent_strong}, stop:1 {accent});
    border-top-color: {g_shade};
    border-bottom-color: {accent_soft};
    padding-top: 8px;
    padding-bottom: 6px;
}}
QPushButton#sessionsNewButton:disabled {{
    background: {recess_mid};
    color: {muted};
    border: 1px solid {g_stroke_soft};
}}
QLabel#sessionsCount,
QLabel#openEditorsCount,
QLabel#outlineCount,
QLabel#explorerBadge {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:1 {g_b});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    border-radius: 9px;
    color: {accent_soft};
    font-weight: 700;
    padding: 0 7px;
}}
QToolButton#sessionAction {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:1 {g_b});
    border: 1px solid transparent;
    border-top-color: {g_spec};
    border-radius: 7px;
    color: {muted};
    padding: 1px 4px;
}}
QToolButton#sessionAction:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_hover}, stop:1 {g_a});
    border: 1px solid {g_stroke};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    color: {text};
}}
QPushButton#sessionsEmptyAction {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
    border-bottom-color: {accent_25};
    border-radius: 10px;
    color: {accent_soft};
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton#sessionsEmptyAction:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_45}, stop:1 {accent_20});
    border-color: {accent_70};
}}
QToolButton#sessionsCollapseButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: {muted};
    padding: 2px 4px;
}}
QToolButton#sessionsCollapseButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_hover}, stop:1 {g_b});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    color: {text};
}}
QToolButton#sessionsFilterButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: {muted};
    padding: 3px 8px;
    font-size: 7.75pt;
    font-weight: 600;
}}
QToolButton#sessionsFilterButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:1 {g_b});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    color: {text};
}}
QToolButton#sessionsFilterButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
    border-bottom-color: {accent_25};
    color: {accent_soft};
}}
QLabel#sessionTitle {{
    font-size: 9pt;
    font-weight: 500;
}}
QLabel#sessionMeta {{
    font-size: 7.25pt;
}}
QToolButton#sessionsToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: {muted};
    padding: 3px 5px;
}}
QToolButton#sessionsToolButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_hover}, stop:1 {g_b});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    color: {text};
}}
QToolButton#sessionsToolButton:pressed {{
    background: {recess_hi};
    border-color: {g_shade};
}}

/* ---- Search and Source Control panes ----------------------------- */
QWidget#searchPanelBody,
QWidget#searchPanelHeader,
QWidget#searchReplaceBar {{
    background: transparent;
    border: none;
}}
QWidget#gitCommitBox {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:0.55 {g_b}, stop:1 {g_a});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    border-radius: 12px;
}}
QLineEdit#searchFilterInput,
QLineEdit#gitCommitInput,
QLineEdit#gitNewBranchInput,
QLineEdit#searchPanelBody QLineEdit#searchBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {recess_hi}, stop:0.35 {recess_mid}, stop:1 {recess_lo});
    color: {text};
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_shade};
    border-bottom-color: {g_spec};
    border-radius: 9px;
    padding: 4px 9px;
}}
QLineEdit#searchFilterInput:focus,
QLineEdit#gitCommitInput:focus,
QLineEdit#gitNewBranchInput:focus,
QLineEdit#searchPanelBody QLineEdit#searchBar:focus {{
    border: 1px solid {accent_55};
    border-top-color: {accent_25};
    border-bottom-color: {accent_soft_70};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {recess_mid}, stop:1 {g_a});
}}
QToolButton#searchOptionButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:0.55 {g_b}, stop:1 {recess_mid});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    border-radius: 7px;
    padding: 3px 6px;
    color: {muted};
}}
QToolButton#searchOptionButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_hover}, stop:1 {g_b});
    border: 1px solid {g_stroke};
    border-top-color: {g_spec};
    color: {text};
}}
QToolButton#searchOptionButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_45}, stop:0.55 {accent_20}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
    border-bottom-color: {accent_25};
    color: {accent_soft};
}}
QComboBox#flatCombo {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:1 {g_b});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    border-radius: 8px;
}}
QTreeWidget#flatTree {{
    background: transparent;
    border: none;
    outline: 0;
}}
QTreeWidget#flatTree::item {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 3px 6px;
    margin: 1px 4px;
    color: {muted};
}}
QTreeWidget#flatTree::item:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {g_hover}, stop:1 {g_a});
    border: 1px solid {g_stroke};
    color: {text};
}}
QTreeWidget#flatTree::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent_45}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    color: {text};
}}

/* ---- Agent sidebar header toggles: beveled strip pills ----------- */
QToolButton#kali-strip-btn {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:0.55 transparent, stop:1 {g_b});
    border: 1px solid transparent;
    border-top-color: {g_spec};
    border-radius: 8px;
    padding: 3px 6px;
    color: {muted};
}}
QToolButton#kali-strip-btn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_hover}, stop:0.55 {g_a}, stop:1 {g_b});
    border: 1px solid {g_stroke};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    color: {text};
}}
QToolButton#kali-strip-btn:pressed {{
    background: {recess_hi};
    border-color: {g_shade};
    padding-top: 4px;
    padding-bottom: 2px;
}}
QToolButton#kali-strip-btn:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_45}, stop:0.55 {accent_20}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
    border-bottom-color: {accent_25};
    color: {accent_soft};
}}

/* ---- Command palette rows: painted selection cards --------------- */
QWidget#paletteRow {{
    background: transparent;
    border: none;
}}
QListWidget#paletteList::item,
QListWidget#paletteList::item:selected,
QListWidget#paletteList::item:hover {{
    background: transparent;
    border: none;
}}

/* ---- Settings navigation rail: painted 3D pills ------------------ */
QListWidget#settingsNavigation {{
    background: transparent;
    border: none;
    border-right: 1px solid {g_stroke_soft};
    outline: 0;
    padding: 4px 2px;
}}
QListWidget#settingsNavigation::item,
QListWidget#settingsNavigation::item:selected,
QListWidget#settingsNavigation::item:hover:!selected {{
    background: transparent;
    border: none;
    padding: 0;
    margin: 0;
}}

/* ---- Extensions view: painted cards + glazed controls ------------ */
QWidget#extensionsToolbar,
QWidget#extensionsContainer,
QWidget#extensionsView {{
    background: transparent;
    border: none;
}}
QLineEdit#extensionSearchInput {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {recess_hi}, stop:0.35 {recess_mid}, stop:1 {recess_lo});
    color: {text};
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_shade};
    border-bottom-color: {g_spec};
    border-radius: 9px;
    padding: 4px 9px;
}}
QLineEdit#extensionSearchInput:focus {{
    border: 1px solid {accent_55};
    border-top-color: {accent_25};
    border-bottom-color: {accent_soft_70};
}}
QToolButton#extensionsRefreshButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:1 {g_b});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    border-radius: 8px;
    padding: 3px;
}}
QToolButton#extensionsRefreshButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_hover}, stop:1 {g_b});
    border-color: {g_stroke};
    border-top-color: {g_spec};
}}
QToolButton#extensionAction {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:1 {g_b});
    color: {text};
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-bottom-color: {g_shade};
    border-radius: 8px;
    padding: 3px 8px;
}}
QToolButton#extensionAction:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {accent_35}, stop:1 {accent_12});
    border: 1px solid {accent_55};
    border-top-color: {accent_soft_70};
    color: {text};
}}
QLabel#extensionBadge {{
    color: {accent_soft};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g_a}, stop:1 {g_b});
    border: 1px solid {g_stroke_soft};
    border-top-color: {g_spec};
    border-radius: 6px;
    padding: 1px 6px;
}}
QLabel#extensionBadge[disabled="true"] {{
    color: {muted};
}}

/* ---- Plan sidebar: painted step cards ---------------------------- */
QWidget#sidebarPlanPanel,
QWidget#sidebarPlanHeader,
QWidget#sidebarPlanFooter,
QWidget#sidebarPlanSteps,
QScrollArea#sidebarPlanScroll {{
    background: transparent;
    border: none;
}}
QFrame#sidebarPlanStepRow,
QFrame#sidebarPlanStepRow[state="in_progress"],
QFrame#sidebarPlanStepRow[state="running"],
QFrame#sidebarPlanStepRow[state="completed"],
QFrame#sidebarPlanStepRow[state="done"] {{
    background: transparent;
    border: none;
}}
QProgressBar#sidebarPlanBar {{
    background: {recess_hi};
    border: 1px solid {g_stroke_soft};
    border-radius: 3px;
}}
QProgressBar#sidebarPlanBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_soft}, stop:1 {accent_strong});
    border-radius: 3px;
}}

/* ---- Sidebar scrollbars: slim luminous rails --------------------- */
QWidget#sessionsSidebar QScrollBar:vertical,
QWidget#explorerPanel QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px 1px;
}}
QWidget#sessionsSidebar QScrollBar::handle:vertical,
QWidget#explorerPanel QScrollBar::handle:vertical {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g_stroke}, stop:0.5 {accent_25}, stop:1 {g_stroke});
    border-radius: 3px;
    min-height: 28px;
    margin: 2px;
}}
QWidget#sessionsSidebar QScrollBar::handle:vertical:hover,
QWidget#explorerPanel QScrollBar::handle:vertical:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {g_stroke}, stop:0.5 {accent_55}, stop:1 {g_stroke});
}}
"""
