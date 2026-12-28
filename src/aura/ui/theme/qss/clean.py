"""Clean lightweight polish layer shared by every theme."""
# ruff: noqa: E501
from __future__ import annotations

from pathlib import Path
from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.metrics import MONO_STACK, RADIUS
from aura.ui.theme.palettes import LIGHT_THEMES


def _clean_lightweight_qss(theme: str, t: dict[str, Any]) -> str:
    """Final polish pass: flat, hairline, airy chrome.

    Appended after the component styles so every theme shares one quiet visual
    language: no bevel highlights, low-contrast hairlines instead of boxes,
    transparent resting buttons, focus-only accent rings and roomier rows.
    """
    accent = t["accent"]
    accent_soft = t["accent_soft"]
    accent_border = t.get("accent_border", accent)
    accent_subtle = _rgba(accent, 0.08)
    border = t["border"]
    border_strong = t.get("border_strong", border)
    border_subtle = t.get("border_subtle", border)
    surface = t["surface"]
    surface_alt = t.get("surface_alt", surface)
    surface_hover = t.get("surface_hover", surface_alt)
    surface_recessed = t.get("surface_recessed", surface_alt)
    text = t["text"]
    muted = t["text_muted"]
    faint = t["text_faint"]
    selection = t["selection"]
    primary_fg = "#061018" if theme == "cyber" else "#ffffff"
    icons_dir = (Path(__file__).resolve().parents[2] / "assets" / "icons").as_posix()
    menu_check = "check_ink.svg" if theme in LIGHT_THEMES else "check.svg"

    if theme == "cursor":
        r_xs, r_sm, r_md, r_lg, _r_xl, r_pill = 2, 4, 6, 8, 10, 9999
    else:
        r_xs, r_sm, r_md, r_lg, _r_xl, r_pill = (
            RADIUS["xs"], RADIUS["sm"], RADIUS["md"], RADIUS["lg"], RADIUS["xl"], RADIUS["pill"],
        )

    return f"""
/* ======================================================
   Clean Lightweight — final polish layer
   ====================================================== */

/* Flatten every bevel highlight to a single hairline */
QFrame#kali-panel-3d, QWidget#kali-panel-3d, QScrollArea#kali-panel-3d,
QFrame#kali-card-3d, QWidget#kali-card-3d,
QFrame#contextCard, QFrame#panelCard, QFrame#settingsCard,
QFrame#toolCard, QFrame#thoughtCard, QFrame#planCard,
QFrame#emptyStateCard, QFrame#welcomeCard,
QFrame#resultCard, QFrame#taskCard, QFrame#approvalCard,
QFrame#activityRow, QFrame#kali-empty-card, QFrame#kali-trace-3d,
QFrame#kali-code-block-3d, QGroupBox, QPushButton, QToolButton#compactAction,
QPushButton#compactButton, QPushButton#starterBtn, QPushButton#starterCard {{
    border-top-color: {border_subtle};
}}

/* Window chrome: quiet, flat, one hairline below */
QFrame#kali-titlebar {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {border_subtle};
    min-height: 32px;
    max-height: 32px;
}}
QLabel#kali-title-icon {{
    background: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
}}
QLabel#kali-title-label {{
    color: {text};
    font-size: 9.5pt;
    font-weight: 600;
    letter-spacing: 0.4px;
}}
QToolBar#appHeaderBar {{
    background: {t["bg"]};
    border: none;
    border-bottom: 1px solid {border_subtle};
}}
QToolBar#navRail {{
    background: {t["sidebar"]};
    border: none;
    border-right: 1px solid {border_subtle};
    padding: 6px 5px;
    spacing: 5px;
}}
QToolButton#railButton {{
    border-radius: {r_md}px;
}}
QToolButton#railButton:hover {{
    background: {surface_alt};
    border: 1px solid transparent;
}}
QToolButton#railButton:checked {{
    background: {accent_subtle};
    color: {accent_soft};
    border: 1px solid transparent;
    border-left: 1px solid transparent;
    border-radius: {r_md}px;
    padding-left: 0px;
    font-weight: 600;
}}

/* Surfaces: cards sit on background, no raised borders */
QFrame#kali-panel-3d, QWidget#kali-panel-3d, QFrame#kali-card-3d, QWidget#kali-card-3d,
QFrame#contextCard, QFrame#panelCard, QFrame#settingsCard,
QFrame#emptyStateCard, QFrame#welcomeCard, QFrame#resultCard,
QFrame#kali-empty-card {{
    background: {surface};
    border: 1px solid {border_subtle};
    border-radius: {r_lg}px;
}}
QFrame#kali-well-3d, QWidget#kali-well-3d {{
    background: {surface_recessed};
    border: 1px solid {border_subtle};
    border-radius: {r_md}px;
}}
QFrame#emptyStateCard {{
    background: transparent;
    border: none;
}}
QLabel#emptyState {{
    color: {faint};
    font-size: 9.5pt;
}}
QScrollArea#kali-well-3d {{
    border: none;
    background: {surface_recessed};
}}

/* Side bars: one hairline, quiet rows */
QWidget#contextSidebar {{
    background: {t["sidebar"]};
    border-right: 1px solid {border_subtle};
}}
QWidget#sessionsSidebar {{
    background: {t["sidebar"]};
    border-right: 1px solid {border_subtle};
}}
QTreeView#explorerTree {{
    background: {t["sidebar"]};
    border: none;
}}
QTreeView#explorerTree::item {{
    padding: 3px 6px;
    margin: 0 8px;
    border-radius: {r_sm}px;
    color: {muted};
}}
QTreeView#explorerTree::item:hover {{
    background: {surface_alt};
    color: {text};
}}
QTreeView#explorerTree::item:selected {{
    background: {selection};
    color: {text};
}}

/* Lists and trees: hairline containers, calm selection */
QTreeView, QTreeWidget, QListView, QListWidget, QTableView, QTableWidget {{
    background-color: {t["bg"]};
    border: 1px solid {border_subtle};
    border-radius: {r_md}px;
}}
QTreeView::item, QTreeWidget::item, QListView::item, QListWidget::item {{
    padding: 7px 10px;
    border-radius: {r_sm}px;
    margin: 1px 2px;
}}
QTreeView::item:selected, QTreeWidget::item:selected, QListView::item:selected,
QListWidget::item:selected, QTableView::item:selected, QTableWidget::item:selected {{
    background: {selection};
    color: {text};
}}

/* Buttons: ghost at rest, soft fill on hover, solid accent for primary */
QPushButton {{
    background: transparent;
    border: 1px solid {border};
    border-radius: {r_md}px;
    padding: 5px 12px;
    color: {text};
}}
QPushButton:hover {{
    background: {surface_alt};
    border-color: {border_strong};
}}
QPushButton:pressed {{
    background: {surface_hover};
    border-color: {border_strong};
}}
QPushButton[primary="true"], QPushButton#kali-btn-primary-3d, QToolButton#kali-btn-primary-3d,
QPushButton#compactButton[primary="true"] {{
    background: {accent};
    color: {primary_fg};
    border: 1px solid {accent};
    border-top-color: {accent};
}}
QPushButton[primary="true"]:hover, QPushButton#kali-btn-primary-3d:hover:!disabled,
QToolButton#kali-btn-primary-3d:hover:!disabled, QPushButton#compactButton[primary="true"]:hover {{
    background: {accent_soft};
    border-color: {accent_soft};
}}
QPushButton#kali-btn-secondary-3d, QToolButton#kali-btn-secondary-3d,
QPushButton#compactButton[secondary="true"] {{
    background: transparent;
    border: 1px solid {border};
    color: {muted};
}}
QPushButton#kali-btn-secondary-3d:hover:!disabled, QToolButton#kali-btn-secondary-3d:hover:!disabled,
QPushButton#compactButton[secondary="true"]:hover {{
    background: {surface_alt};
    border-color: {border_strong};
    color: {text};
}}
QPushButton#compactButton {{
    padding: 3px 7px;
    min-width: 0px;
    min-height: 18px;
    font-size: 8pt;
}}
QPushButton#gitCommitButton {{
    background: {accent};
    color: {primary_fg};
    border: 1px solid {accent};
    border-radius: {r_sm}px;
    padding: 4px 10px;
    min-height: 22px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QPushButton#gitCommitButton:hover {{
    background: {accent_soft};
    border-color: {accent_soft};
}}
QPushButton#gitCommitButton:disabled {{
    background: {surface_alt};
    color: {faint};
    border-color: {border_subtle};
}}
QToolButton#gitCommitMenuButton {{
    background: {surface};
    color: {muted};
    border: 1px solid {border};
    border-radius: {r_sm}px;
    padding: 0px 5px;
    min-width: 22px;
    min-height: 22px;
}}
QToolButton#gitCommitMenuButton:hover {{
    background: {surface_alt};
    border-color: {accent};
    color: {text};
}}
QToolButton#gitCommitMenuButton::menu-indicator {{ image: none; width: 0px; }}
QPushButton#kali-btn-ghost-3d, QToolButton#kali-btn-ghost-3d {{
    background: transparent;
    border: 1px solid transparent;
    color: {muted};
}}
QPushButton#kali-btn-ghost-3d:hover:!disabled, QToolButton#kali-btn-ghost-3d:hover:!disabled {{
    background: {surface_alt};
    border-color: transparent;
    color: {text};
}}
QMenu::indicator {{
    width: 14px;
    height: 14px;
    margin-left: 4px;
}}
QMenu::indicator:checked {{
    image: url({icons_dir}/{menu_check});
}}
QMenu::right-arrow {{
    image: url({icons_dir}/chevron_right.svg);
    width: 10px;
    height: 10px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    background: transparent;
    border: none;
    width: 16px;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url({icons_dir}/chevron_up.svg);
    width: 9px;
    height: 9px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url({icons_dir}/chevron_down.svg);
    width: 9px;
    height: 9px;
}}
QToolButton#headerPill, QComboBox#headerPill {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    color: {muted};
}}
QToolButton#headerPill:hover, QComboBox#headerPill:hover {{
    background: {surface_alt};
    border-color: transparent;
    color: {text};
}}

/* Inputs: filled, borderless at rest, accent ring on focus only */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QFontComboBox {{
    background-color: {surface_alt};
    color: {text};
    border: 1px solid transparent;
    border-radius: {r_md}px;
    padding: 5px 10px;
    min-height: 24px;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QFontComboBox:hover {{
    background-color: {surface_hover};
    border-color: transparent;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QFontComboBox:focus {{
    background-color: {surface};
    border: 1px solid {accent};
}}
QComboBox QAbstractItemView {{
    background-color: {surface};
    border: 1px solid {border};
    border-radius: {r_sm}px;
    padding: 4px;
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox::down-arrow {{
    image: url({icons_dir}/chevron_down.svg);
    width: 10px;
    height: 10px;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 15px;
    height: 15px;
    border-radius: {r_xs}px;
    border: 1px solid {border_strong};
    background: {surface};
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {accent};
}}
QCheckBox::indicator:checked {{
    background-color: {accent};
    border-color: {accent};
    image: url({icons_dir}/check.svg);
}}
QCheckBox, QRadioButton {{
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 1px 2px;
}}
QCheckBox:focus, QRadioButton:focus {{
    border-color: {accent};
}}
QCheckBox:disabled, QRadioButton:disabled {{
    color: {muted};
}}
QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 9px;
    padding: 0;
}}
QRadioButton::indicator:checked {{
    background-color: {accent};
    border-color: {accent};
}}

/* Tabs: flat underline, selected merges into its surface */
QTabWidget::pane {{
    border: none;
    border-top: 1px solid {border_subtle};
    background: {t["bg"]};
}}
QTabBar {{
    background: transparent;
}}
QTabBar::tab {{
    background: transparent;
    color: {muted};
    border: none;
    border-bottom: 2px solid transparent;
    padding: 7px 12px;
}}
QTabBar::tab:hover:!selected {{
    background: transparent;
    color: {text};
}}
QTabBar::tab:selected {{
    color: {text};
    border-bottom: 2px solid {accent};
}}
QTabBar::close-button {{
    image: url({icons_dir}/close.svg);
    background: transparent;
    border-radius: {r_xs}px;
    width: 14px;
    height: 14px;
    padding: 2px;
}}
QTabBar::close-button:hover {{
    background: {surface_hover};
}}
QTabWidget#editorTabs QTabBar, QTabWidget#editorTabsB QTabBar, QTabWidget#editorTabsC QTabBar, QTabWidget#editorTabsD QTabBar {{
    background: {t["bg"]};
}}
QTabWidget#editorTabs QTabBar::tab, QTabWidget#editorTabsB QTabBar::tab, QTabWidget#editorTabsC QTabBar::tab, QTabWidget#editorTabsD QTabBar::tab {{
    background: {t["bg"]};
    color: {muted};
    border: none;
    border-top: none;
    padding: 7px 14px 6px 14px;
    min-width: 88px;
    max-width: 220px;
}}
QTabWidget#editorTabs QTabBar::tab:hover:!selected, QTabWidget#editorTabsB QTabBar::tab:hover:!selected, QTabWidget#editorTabsC QTabBar::tab:hover:!selected {{
    background: {surface_alt};
    color: {text};
}}
QTabWidget#editorTabs QTabBar::tab:selected, QTabWidget#editorTabsB QTabBar::tab:selected, QTabWidget#editorTabsC QTabBar::tab:selected, QTabWidget#editorTabsD QTabBar::tab:selected,
QTabBar#editorTabBar::tab:selected {{
    background: {t["editor_bg"]};
    color: {text};
    border-top: none;
    font-weight: 500;
}}

QFrame#sessionsSidebar, QWidget#sessionsSidebar {{
    border-right: 1px solid {border_subtle};
}}
QFrame#kali-empty-card {{
    background: transparent;
    border: none;
}}
QFrame#kali-fanout-card-3d, QFrame#kali-verification-gate-3d {{
    background: {surface};
    border: 1px solid {border_subtle};
    border-radius: {r_md}px;
}}
QFrame#fanoutRow {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {r_sm}px;
}}
QFrame#fanoutRow:hover {{
    background: {surface_alt};
}}
QFrame#kali-checkpoint-bar-3d {{
    background: transparent;
    border: none;
    border-top: 1px solid {border_subtle};
}}
QPushButton#kali-checkpoint-chip {{
    background: {surface_alt};
    color: {muted};
    border: 1px solid {border};
    border-radius: {r_pill}px;
    padding: 3px 10px;
    font-size: 8pt;
    min-height: 18px;
}}
QPushButton#kali-checkpoint-chip:hover {{
    background: {surface_hover};
    color: {text};
    border-color: {border_strong};
}}
QTextEdit#verificationOutput {{
    background: {t["editor_bg"]};
    color: {text};
    border: 1px solid {border_subtle};
    border-radius: {r_sm}px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    padding: 6px;
}}
QWidget#problemsPanel, QWidget#historyPage {{
    background: {t["bg"]};
}}
QWidget#openEditorsHeaderRow, QWidget#outlineHeaderRow, QWidget#timelineHeaderRow,
QWidget#debugSection, QWidget#debugSectionHeaderRow,
QWidget#kali-fanout-body {{
    background: transparent;
    border: none;
}}

/* Panels, status bar, splitter */
QDockWidget::title {{
    background: transparent;
    color: {faint};
    border-bottom: 1px solid {border_subtle};
    padding: 8px 12px;
    letter-spacing: 0.5px;
}}
QStatusBar {{
    background: {t["sidebar"]};
    border-top: 1px solid {border_subtle};
}}
QSplitter::handle {{
    background-color: {border_subtle};
}}
QSplitter::handle:hover {{
    background-color: {accent};
}}

/* Menus & tooltips: clean floating cards */
QMenu {{
    background-color: {surface};
    border: 1px solid {border};
    border-radius: {r_lg}px;
    padding: 6px;
}}
QMenu::item {{
    padding: 6px 22px 6px 10px;
    border-radius: {r_sm}px;
}}
QMenu::item:selected {{
    background-color: {surface_alt};
    color: {text};
}}
QToolTip {{
    background-color: {surface};
    color: {text};
    border: 1px solid {border_strong};
    padding: 5px 9px;
    border-radius: {r_sm}px;
}}

/* Scrollbars: slim, quiet thumb */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {border_strong};
    border-radius: 3px;
    min-height: 32px;
    margin: 2px;
}}
QScrollBar::handle:vertical:hover {{
    background: {faint};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {border_strong};
    border-radius: 3px;
    min-width: 32px;
    margin: 2px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {faint};
}}

/* ======================================================
   Editor start page — VS Code welcome language
   ====================================================== */
QWidget#welcomeOverlay {{
    background: {t["editor_bg"]};
}}
QLabel#welcomeTitle {{
    color: {text};
    font-size: 16pt;
    font-weight: 600;
    padding: 0;
}}
QLabel#welcomeSubtitle {{
    color: {muted};
    font-size: 9.5pt;
    padding: 0;
}}
QPushButton#welcomeAction {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {r_md}px;
    padding: 0;
    min-height: 36px;
    max-height: 36px;
    text-align: left;
}}
QPushButton#welcomeAction:hover {{
    background: {surface_alt};
    border-color: {border_subtle};
}}
QLabel#welcomeActionTitle {{
    color: {text};
    font-size: 9.5pt;
    background: transparent;
    border: none;
}}
QLabel#welcomeShortcut {{
    color: {faint};
    font-family: {MONO_STACK};
    font-size: 8pt;
    background: transparent;
    border: none;
}}

/* ======================================================
   Search view — VS Code sidebar language
   ====================================================== */
QLineEdit#searchBar {{
    background: {surface_alt};
    color: {text};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 4px 8px;
    min-height: 24px;
    font-size: 8.5pt;
}}
QLineEdit#searchBar:hover {{
    background: {surface_hover};
    border-color: transparent;
    color: {text};
}}
QLineEdit#searchBar:focus {{
    background: {surface};
    border: 1px solid {accent};
    color: {text};
}}
QLabel#searchStatus {{
    color: {faint};
    font-size: 8pt;
    padding: 1px 2px;
}}
QTreeWidget#searchResultsTree {{
    background: transparent;
    color: {muted};
    border: none;
    outline: none;
    padding: 2px 0;
    font-size: 8.5pt;
}}
QTreeWidget#searchResultsTree::item {{
    padding: 3px 4px;
    border-radius: {r_sm}px;
    border: none;
}}
QTreeWidget#searchResultsTree::item:hover {{
    background: {surface_alt};
    color: {text};
}}
QTreeWidget#searchResultsTree::item:selected {{
    background: {selection};
    color: {text};
}}

/* ======================================================
   Source Control view — VS Code sidebar language
   ====================================================== */
QWidget#gitBranchRow, QWidget#gitBranchToolsRow {{
    background: transparent;
    border: none;
}}
QWidget#gitCommitBox {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {border_subtle};
}}
QComboBox#flatCombo {{
    background: transparent;
    color: {text};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 2px 6px;
    min-height: 22px;
    font-size: 9pt;
    font-weight: 600;
}}
QComboBox#flatCombo:hover {{
    background: {surface_alt};
    border-color: transparent;
}}
QComboBox#flatCombo:focus {{
    border-color: {accent};
}}
QLineEdit#gitCommitInput {{
    background: {surface_alt};
    color: {text};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 5px 8px;
    min-height: 28px;
    font-size: 9pt;
}}
QLineEdit#gitCommitInput:hover {{
    background: {surface_hover};
    border-color: transparent;
}}
QLineEdit#gitCommitInput:focus {{
    background: {surface};
    border: 1px solid {accent};
}}
QLineEdit#gitNewBranchInput {{
    background: {surface_alt};
    color: {text};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 4px 8px;
    min-height: 24px;
    font-size: 8.5pt;
}}
QLineEdit#gitNewBranchInput:hover {{
    background: {surface_hover};
}}
QLineEdit#gitNewBranchInput:focus {{
    background: {surface};
    border: 1px solid {accent};
}}
QLabel#gitStatusLine {{
    color: {faint};
    font-size: 8pt;
    padding: 2px 8px;
}}
QPlainTextEdit#gitDiffView {{
    background: {t["editor_bg"]};
    color: {text};
    border: 1px solid {border_subtle};
    border-radius: {r_sm}px;
    font-family: {MONO_STACK};
    font-size: 8.5pt;
}}

/* ======================================================
   Explorer — VS Code sidebar language
   ====================================================== */
QWidget#explorerTabRow {{
    background: {t["sidebar"]};
    border: none;
}}
QToolButton#explorerTabButton {{
    background: transparent;
    color: {muted};
    border: none;
    border-radius: {r_sm}px;
    min-width: 24px;
    min-height: 24px;
    padding: 3px;
}}
QToolButton#explorerTabButton:hover {{
    background: {surface_alt};
    color: {text};
}}
QToolButton#explorerTabButton:checked {{
    background: {accent_subtle};
    color: {accent_soft};
}}
QFrame#projectSelector {{
    background: transparent;
    border: none;
    border-radius: 0;
    min-height: 28px;
}}
QFrame#projectSelector:hover {{
    background: {surface_alt};
}}
QFrame#projectSelector:focus {{
    border: 1px solid {accent_border};
}}
QLabel#projectSelectorName {{
    color: {text};
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 0.8px;
}}
QWidget#explorerFilterBar {{
    background: {t["sidebar"]};
    border: none;
    border-bottom: 1px solid {border_subtle};
}}
QLineEdit#explorerFilterInput {{
    background: {surface_alt};
    color: {text};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 3px 8px;
    min-height: 22px;
    max-height: 24px;
    font-size: 8.5pt;
}}
QLineEdit#explorerFilterInput:hover {{
    background: {surface_hover};
    border-color: transparent;
}}
QLineEdit#explorerFilterInput:focus {{
    background: {surface};
    border-color: {accent};
}}
QFrame#explorerActionBar {{
    background: transparent;
    border: none;
}}
QToolButton#explorerActionButton {{
    background: transparent;
    border: none;
    border-radius: {r_sm}px;
}}
QToolButton#explorerActionButton:hover {{
    background: {surface_hover};
}}
QTreeView#explorerTree {{
    background: {t["sidebar"]};
    border: none;
    outline: none;
    padding: 4px 2px;
    show-decoration-selected: 0;
    selection-background-color: transparent;
    selection-color: {text};
}}
QTreeView#explorerTree::item {{
    color: {muted};
    border: none;
    border-radius: {r_sm}px;
    padding: 0 4px;
    margin: 0 4px;
}}
QTreeView#explorerTree::item:hover {{
    background: {surface_alt};
    color: {text};
}}
QTreeView#explorerTree::item:selected {{
    background: {selection};
    color: {text};
}}
QTreeView#explorerTree::branch {{
    background: transparent;
    border: none;
}}
QTreeView#explorerTree::branch:selected,
QTreeView#explorerTree::branch:hover {{
    background: transparent;
}}
QTreeView#explorerTree::branch:has-children:!has-siblings:closed,
QTreeView#explorerTree::branch:closed:has-children:has-siblings {{
    border-image: none;
    image: url({icons_dir}/chevron_right.svg);
}}
QTreeView#explorerTree::branch:open:has-children:!has-siblings,
QTreeView#explorerTree::branch:open:has-children:has-siblings {{
    border-image: none;
    image: url({icons_dir}/chevron_down.svg);
}}

/* ---- Peek Definition card ------------------------------------------ */
QFrame#definitionPeek {{
    background: {surface};
    border: 1px solid {border};
    border-radius: {r_md}px;
}}
QLabel#definitionPeekTitle {{
    color: {text};
    font-weight: 600;
}}
QPlainTextEdit#definitionPeekCode {{
    background: {surface_alt};
    border: 1px solid {border_subtle};
    border-radius: {r_sm}px;
    color: {text};
    font-family: "JetBrains Mono", "Cascadia Code", monospace;
    font-size: 9pt;
}}
QPushButton#definitionPeekOpen {{
    background: {accent};
    color: {primary_fg};
    border: 1px solid {accent};
    border-radius: {r_sm}px;
    padding: 3px 10px;
    font-weight: 600;
}}
QPushButton#definitionPeekClose {{
    background: transparent;
    border: 1px solid transparent;
    color: {muted};
    padding: 3px 6px;
}}
QPushButton#definitionPeekClose:hover {{
    background: {surface_alt};
    color: {text};
}}
"""
