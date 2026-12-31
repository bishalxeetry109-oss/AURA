"""Stage 11: KALI Workbench visual language layer.

Appended after every other stylesheet layer so the workbench surfaces share one
consistent chrome language on top of any theme: translucent glass toolbars,
hairline separators, pill tabs with an accent underline, elevated menus and
combo popups, and accent focus rings. Only colours from the active theme tokens
are used so contrast ratios stay within the theme's own palette.
"""
# ruff: noqa: E501
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.metrics import PANEL, RADIUS
from aura.ui.theme.palettes import LIGHT_THEMES


def workbench_qss(theme: str, t: dict[str, Any], density: str = "comfortable") -> str:
    compact = str(density or "").lower() == "compact"
    strip_pad = "4px 8px" if compact else "6px 10px"
    tab_pad = "4px 10px" if compact else "6px 14px"
    row_pad = "2px 5px" if compact else "4px 6px"
    combo_pad = "2px 8px" if compact else "4px 10px"
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    surface = t["surface"]
    surface_alt = t.get("surface_alt", surface)
    surface_hover = t.get("surface_hover", surface_alt)
    text = t["text"]
    muted = t["text_muted"]
    faint = t.get("text_faint", muted)
    border = t["border"]
    border_strong = t.get("border_strong", border)
    selection = t.get("selection", _rgba(accent, 0.16))
    light = theme in LIGHT_THEMES

    glass = _rgba(surface, 0.88 if light else 0.78)
    glass_alt = _rgba(surface_alt, 0.92 if light else 0.84)
    hairline = _rgba(border, 0.62)
    hairline_soft = _rgba(border, 0.38)
    accent_tint = _rgba(accent, 0.14)
    accent_tint_strong = _rgba(accent, 0.22)
    accent_ring = _rgba(accent, 0.55)
    hover_fill = _rgba(surface_hover, 0.9 if light else 0.8)

    r_sm = RADIUS["sm"]
    r_md = RADIUS["md"]
    r_lg = RADIUS["lg"]
    r_xl = RADIUS["xl"]
    r_pill = RADIUS["pill"]
    status_h = PANEL["statusbar"]

    return f"""
/* KALI Workbench — Stage 11 redesign layer */
QMainWindow, QDialog {{
    background: transparent;
}}

/* -- panel chrome: one translucent glass strip per surface -------------- */
#panelToolbar, #editorToolbar, #explorerHeader, #chatHeader, #planHeader,
#activityHeader, #contextHeader, #previewHeader {{
    background: {glass};
    border: none;
    border-bottom: 1px solid {hairline};
    padding: {strip_pad};
}}

#panelToolbar QLabel, #editorToolbar QLabel, #explorerHeader QLabel {{
    color: {muted};
    font-size: 8.5pt;
    font-weight: 600;
}}

QDockWidget {{
    font-size: 8.5pt;
    font-weight: 600;
    color: {muted};
    margin: 0px;
}}
QDockWidget::title {{
    background: {glass};
    color: {muted};
    padding: 7px 12px;
    border: none;
    border-bottom: 1px solid {hairline};
    text-align: left;
}}
QDockWidget::close-button, QDockWidget::float-button {{
    background: transparent;
    border: none;
    border-radius: {r_sm}px;
    padding: 2px;
}}
QDockWidget::close-button:hover, QDockWidget::float-button:hover {{
    background: {accent_tint};
}}

/* -- editor tab strip: pill tabs with an accent underline ---------------- */
#editorTabs QTabBar::tab {{
    background: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-bottom: 2px solid transparent;
    border-top-left-radius: {r_lg}px;
    border-top-right-radius: {r_lg}px;
    padding: {tab_pad};
    margin: {2 if compact else 4}px 2px 0px 2px;
    font-size: 9pt;
}}
#editorTabs QTabBar::tab:hover {{
    color: {text};
    background: {hover_fill};
    border-color: {hairline_soft};
    border-bottom-color: {hairline};
}}
#editorTabs QTabBar::tab:selected {{
    color: {text};
    background: {glass_alt};
    border-color: {hairline};
    border-bottom-color: {accent};
}}
#editorTabs QTabBar::close-button {{
    border-radius: {r_sm}px;
    padding: 2px;
}}
#editorTabs QTabBar::close-button:hover {{
    background: {accent_tint_strong};
}}

/* -- activity rail: glass column with pill selection --------------------- */
#activityRail, #activityBar {{
    background: {glass};
    border-right: 1px solid {hairline};
}}
#activityRail QToolButton, #activityBar QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {r_lg}px;
    padding: 6px;
    margin: 2px 4px;
    color: {muted};
}}
#activityRail QToolButton:hover, #activityBar QToolButton:hover {{
    color: {text};
    background: {hover_fill};
    border-color: {hairline_soft};
}}
#activityRail QToolButton:checked, #activityBar QToolButton:checked {{
    color: {accent};
    background: {accent_tint};
    border-color: {accent_ring};
}}
#activityRail QToolButton:focus, #activityBar QToolButton:focus {{
    border-color: {accent_ring};
}}

/* -- status bar: floating capsule with quiet indicators ------------------ */
QStatusBar {{
    background: {glass};
    border-top: 1px solid {hairline};
    min-height: {status_h}px;
    padding: 2px 10px;
    color: {muted};
    font-size: 8.5pt;
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel#projectIndicator,
QStatusBar QLabel#indexIndicator,
QStatusBar QLabel#modelIndicator,
QStatusBar QLabel#usageIndicator,
QStatusBar QLabel#costIndicator,
QStatusBar QLabel#budgetIndicator,
QStatusBar QLabel#agentIndicator,
QStatusBar QLabel#cursorIndicator,
QStatusBar QLabel#indentIndicator,
QStatusBar QLabel#encodingIndicator,
QStatusBar QLabel#eolIndicator,
QStatusBar QLabel#langIndicator,
QStatusBar QLabel#blameIndicator {{
    color: {muted};
    background: transparent;
    border: 1px solid transparent;
    border-radius: {r_pill}px;
    padding: 1px 8px;
    font-size: 8.5pt;
}}
QStatusBar QLabel#projectIndicator:hover,
QStatusBar QLabel#indexIndicator:hover,
QStatusBar QLabel#modelIndicator:hover,
QStatusBar QLabel#usageIndicator:hover,
QStatusBar QLabel#costIndicator:hover,
QStatusBar QLabel#agentIndicator:hover,
QStatusBar QLabel#cursorIndicator:hover,
QStatusBar QLabel#indentIndicator:hover,
QStatusBar QLabel#encodingIndicator:hover,
QStatusBar QLabel#eolIndicator:hover,
QStatusBar QLabel#langIndicator:hover {{
    color: {text};
    background: {hover_fill};
    border-color: {hairline_soft};
}}
QStatusBar QToolButton#notificationButton,
QStatusBar QToolButton {{
    color: {muted};
    background: transparent;
    border: 1px solid transparent;
    border-radius: {r_pill}px;
    padding: 2px 10px;
}}
QStatusBar QToolButton#notificationButton:hover,
QStatusBar QToolButton:hover {{
    color: {text};
    background: {hover_fill};
    border-color: {hairline_soft};
}}

/* -- inputs, combos and popups: elevated glass cards --------------------- */
QLineEdit, QPlainTextEdit, QTextEdit {{
    background: {_rgba(surface_alt, 0.7)};
    color: {text};
    border: 1px solid {hairline};
    border-radius: {r_md}px;
    selection-background-color: {selection};
    selection-color: {text};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {accent_ring};
}}
QComboBox {{
    background: {glass_alt};
    color: {text};
    border: 1px solid {hairline};
    border-radius: {r_md}px;
    padding: {combo_pad};
    min-height: {18 if compact else 22}px;
}}
QComboBox:hover {{
    border-color: {border_strong};
    background: {hover_fill};
}}
QComboBox:focus, QComboBox:on {{
    border-color: {accent_ring};
}}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView, QMenu, QMenu::item {{
    background: {glass_alt};
    color: {text};
    border: 1px solid {hairline};
    border-radius: {r_lg}px;
    padding: 5px 10px;
    outline: 0;
}}
QComboBox QAbstractItemView {{
    padding: 4px;
    margin-top: 2px;
}}
QComboBox QAbstractItemView::item {{
    border-radius: {r_md}px;
    padding: 5px 8px;
    min-height: 22px;
}}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{
    background: {accent_tint};
    color: {text};
}}
QMenu {{
    padding: 6px;
}}
QMenu::item:selected {{
    background: {accent_tint};
    border-radius: {r_md}px;
}}
QMenu::separator {{
    height: 1px;
    background: {hairline_soft};
    margin: 5px 8px;
}}

/* -- lists and trees: quiet rows, accent selection ---------------------- */
QListWidget, QListView, QTreeView, QTreeWidget {{
    background: transparent;
    border: none;
    color: {text};
    outline: 0;
}}
QListWidget::item, QListView::item, QTreeView::item {{
    border-radius: {r_md}px;
    padding: {row_pad};
}}
QListWidget::item:hover, QListView::item:hover, QTreeView::item:hover {{
    background: {hover_fill};
}}
QListWidget::item:selected, QListView::item:selected, QTreeView::item:selected {{
    background: {accent_tint};
    color: {text};
    border: 1px solid {accent_ring};
}}

/* -- buttons: consistent radii, quiet resting state, accent focus ring --- */
QPushButton, QToolButton {{
    border-radius: {r_md}px;
}}
QPushButton:focus, QToolButton:focus {{
    border: 1px solid {accent_ring};
}}
QPushButton#compactButton {{
    padding: 4px 10px;
    font-size: 8.5pt;
}}
QPushButton#compactButton:hover {{
    background: {hover_fill};
    border-color: {hairline};
}}

/* -- splitter handles: hairline that lights up on hover ------------------ */
QSplitter::handle {{
    background: transparent;
}}
QSplitter::handle:hover {{
    background: {accent_tint_strong};
}}
QSplitter::handle:horizontal {{ width: 6px; }}
QSplitter::handle:vertical {{ height: 6px; }}

/* -- scrollbars: slim, rounded, fade into the surface -------------------- */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {_rgba(border, 0.9)};
    border-radius: {r_pill}px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {accent_ring};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {_rgba(border, 0.9)};
    border-radius: {r_pill}px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {accent_ring};
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0px; width: 0px; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* -- tabs (bottom panels and settings) share the pill language ----------- */
QTabWidget::pane {{
    border: none;
    background: transparent;
}}
QTabBar::tab:!selected {{
    color: {muted};
}}
QTabBar::tab:selected {{
    color: {text};
}}
QTabBar::tab:hover:!selected {{
    color: {text};
}}

/* -- bottom panel tab group: same pill tabs as the editor strip ---------- */
QTabWidget#kali-bottom-tabs::pane {{
    background: {glass};
    border: none;
    border-top: 1px solid {hairline};
    padding: 0px;
}}
QTabWidget#kali-bottom-tabs QTabBar {{ background: transparent; }}
QTabWidget#kali-bottom-tabs QTabBar::tab {{
    background: transparent;
    color: {muted};
    border: none;
    border-bottom: 2px solid transparent;
    border-top-left-radius: {r_lg}px;
    border-top-right-radius: {r_lg}px;
    padding: {tab_pad};
    margin: {2 if compact else 4}px 2px 0px 2px;
    font-size: 8.5pt;
}}
QTabWidget#kali-bottom-tabs QTabBar::tab:hover {{
    color: {text};
    background: {hover_fill};
}}
QTabWidget#kali-bottom-tabs QTabBar::tab:selected {{
    color: {text};
    background: {glass_alt};
    border-bottom-color: {accent};
}}
#panelTabCorner {{
    background: transparent;
}}

/* -- chat cards: same glass card language as the workbench surfaces ------ */
#chatHeaderBar {{
    background: {glass};
    border-bottom: 1px solid {hairline};
}}
#kali-tool-card-3d, #kali-code-block-3d {{
    background: {glass_alt};
    border: 1px solid {hairline};
    border-radius: {r_xl}px;
}}
#kali-code-block-titlebar, #toolActivityHeader {{
    background: transparent;
    border-bottom: 1px solid {hairline_soft};
    border-top-left-radius: {r_xl}px;
    border-top-right-radius: {r_xl}px;
}}
#kali-code-block-title, #chatToolTitle {{
    color: {text};
    font-size: 8.5pt;
    font-weight: 600;
}}
#kali-text-muted {{
    color: {muted};
}}
#kali-chip-3d {{
    background: {accent_tint};
    color: {accent_soft};
    border: 1px solid {accent_ring};
    border-radius: {r_pill}px;
    padding: 1px 8px;
    font-size: 8pt;
}}

/* -- tooltips and chips: elevated, readable ----------------------------- */
QToolTip {{
    background: {glass_alt};
    color: {text};
    border: 1px solid {hairline};
    border-radius: {r_sm}px;
    padding: 5px 8px;
    font-size: 8.5pt;
}}
QLabel#mutedLabel {{
    color: {muted};
}}
QLabel#badge, QLabel#countBadge {{
    border-radius: {r_pill}px;
    padding: 1px 8px;
    background: {accent_tint};
    color: {accent_soft};
    font-size: 8pt;
}}
QFrame#card, QWidget#card {{
    background: {glass_alt};
    border: 1px solid {hairline};
    border-radius: {r_xl}px;
}}
QWidget:disabled {{
    color: {faint};
}}
"""
