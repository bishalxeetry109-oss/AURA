# ruff: noqa: E501
"""Base Qt stylesheet builder shared by every KALI theme."""
from __future__ import annotations

from pathlib import Path

from aura.ui.theme.chat_qss import chat_qss
from aura.ui.theme.color import _rgba
from aura.ui.theme.metrics import FONT_STACK, MONO_STACK, PANEL, RADIUS
from aura.ui.theme.palettes import DARK, LIGHT_THEMES, PALETTES, with_accent
from aura.ui.theme.qss.agent_cards import agent_cards_qss
from aura.ui.theme.qss.auxiliary_surfaces import auxiliary_surfaces_qss
from aura.ui.theme.qss.chat_v2 import chat_v2_qss
from aura.ui.theme.qss.clean import _clean_lightweight_qss
from aura.ui.theme.qss.components import component_qss
from aura.ui.theme.qss.density import compact_qss
from aura.ui.theme.qss.depth import depth_qss
from aura.ui.theme.qss.glass import glass_qss
from aura.ui.theme.qss.main_section import main_section_qss
from aura.ui.theme.qss.notifications import notifications_qss
from aura.ui.theme.qss.pages import page_shell_qss
from aura.ui.theme.qss.panel_views import panel_views_qss
from aura.ui.theme.qss.review_surface import review_surface_qss
from aura.ui.theme.qss.settings_pages import settings_pages_qss
from aura.ui.theme.qss.sidebar3d import sidebar_qss
from aura.ui.theme.qss.sidebar_suite import sidebar_suite_qss
from aura.ui.theme.qss.status import _status_button_qss
from aura.ui.theme.qss.typography import apply_type_scale


def build_qss(theme: str = "dark", *, glass: bool = True, accent: str = "", density: str = "comfortable") -> str:
    """Build the application stylesheet for a concrete theme name."""
    t = with_accent(PALETTES.get(theme, DARK), accent)
    is_cyber = theme == "cyber"
    is_light = theme in LIGHT_THEMES

    primary_fg = "#061018" if is_cyber else "#ffffff"
    top_bevel = t.get("bevel_top", _rgba("#ffffff", 0.08))
    top_bevel_strong = t.get("bevel_top_strong", _rgba("#ffffff", 0.14))
    accent_tint = _rgba(t["accent"], 0.14)
    accent_subtle = _rgba(t["accent"], 0.08)
    success_tint = _rgba(t["success"], 0.12)
    warning_tint = _rgba(t["warning"], 0.12)
    error_tint = _rgba(t["error"], 0.12)
    muted_tint = _rgba(t["text_muted"], 0.12)

    # Use new token names with fallbacks for backward compatibility
    border_strong = t.get("border_strong", t["border"])
    surface_raised = t.get("surface_raised", t["surface_alt"])
    surface_recessed = t.get("surface_recessed", t["surface_alt"])
    border_subtle = t.get("border_subtle", t["border"])
    success_border = t.get("success_border", t["success"])
    warning_border = t.get("warning_border", t["warning"])
    error_border = t.get("error_border", t["error"])
    chat_tool_border = t.get("chat_tool_border", border_subtle)
    icons_dir = (Path(__file__).resolve().parents[2] / "assets" / "icons").as_posix()

    # Pre-compute _rgba values for use in f-string
    error_45 = _rgba(t["error"], 0.45)
    error_06 = _rgba(t["error"], 0.06)
    error_12 = _rgba(t["error"], 0.12)
    error_55 = _rgba(t["error"], 0.55)
    error_35 = _rgba(t["error"], 0.35)
    error_50 = _rgba(t["error"], 0.50)
    accent_45 = _rgba(t["accent"], 0.45)
    accent_32 = _rgba(t["accent"], 0.32)
    accent_30 = _rgba(t["accent"], 0.30)
    accent_25 = _rgba(t["accent"], 0.25)
    accent_35 = _rgba(t["accent"], 0.35)
    success_40 = _rgba(t["success"], 0.40)
    success_35 = _rgba(t["success"], 0.35)
    success_42 = _rgba(t["success"], 0.42)
    success_45 = _rgba(t["success"], 0.45)
    warning_50 = _rgba(t["warning"], 0.50)
    warning_45 = _rgba(t["warning"], 0.45)
    warning_55 = _rgba(t["warning"], 0.55)
    border_45 = _rgba(t["border"], 0.45)
    white_28 = _rgba("#ffffff", 0.28)
    white_12 = _rgba("#ffffff", 0.12)
    black_30 = _rgba("#000000", 0.30)
    white_30 = _rgba("#ffffff", 0.30)

    cyber_extra = ""
    if is_cyber:
        cyber_extra = f"""
/* -- Cyber Theme Specific -- */
QLabel#brandMark {{
    background: {t["neon_primary"]};
    color: #061018;
    border: 1px solid {t["accent_border"]};
}}
QToolButton#railButton:checked {{
    color: {t["neon_primary"]};
    border-left: 2px solid {t["neon_primary"]};
    background: {accent_subtle};
}}
QPushButton:hover {{
    border-color: {t["accent_border"]};
    color: {t["neon_primary"]};
}}
QPushButton[primary="true"]:hover {{
    color: #061018;
    background-color: {t["accent_soft"]};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {t["neon_primary"]};
}}
"""

    if theme == "cursor":
        # Cursor IDE uses tighter, harder radii and flatter elevation.
        r_xs, r_sm, r_md, r_lg, _r_xl, r_pill = 2, 4, 6, 8, 10, 9999
    else:
        _r = RADIUS
        r_xs, r_sm, r_md, r_lg, _r_xl, r_pill = _r["xs"], _r["sm"], _r["md"], _r["lg"], _r["xl"], _r["pill"]

    qss = f"""
/* ======================================================
   KALI IDE — Token-Driven Desktop Design System
   ====================================================== */

* {{
    outline: none;
}}

/* Base reset */
QWidget {{
    color: {t["text"]};
}}

/* ======================================================
   KALI 3D Surface System — matches web kali-* classes
   ====================================================== */

/* Elevated panel with top bevel highlight and shadow */
QFrame#kali-panel-3d, QWidget#kali-panel-3d, QScrollArea#kali-panel-3d {{
    background: {surface_raised};
    border: 1px solid {t["border"]};
    border-top-color: {top_bevel};
    border-radius: {r_lg}px;
}}
QFrame#kali-panel-3d:hover, QWidget#kali-panel-3d:hover {{
    border-color: {border_strong};
}}

/* Elevated card with subtle elevation */
QFrame#kali-card-3d, QWidget#kali-card-3d {{
    background: {surface_raised};
    border: 1px solid {t["border"]};
    border-top-color: {top_bevel};
    border-radius: {r_lg}px;
}}

/* Recessed well - for input areas, code blocks, chat composer */
QFrame#kali-well-3d, QWidget#kali-well-3d, QScrollArea#kali-well-3d {{
    background: {surface_recessed};
    border: 1px solid {t["border"]};
    border-top-color: {black_30 if not is_light else white_30};
    border-radius: {r_md}px;
}}
QFrame#kali-well-3d:focus-within, QWidget#kali-well-3d:focus-within {{
    border-color: {t["accent"]};
    background: {surface_recessed};
}}

/* Primary button - tactile 3D press with accent gradient */
QPushButton#kali-btn-primary-3d, QToolButton#kali-btn-primary-3d {{
    background: {t["accent_soft"]};
    color: {primary_fg};
    border: 1px solid {t["accent_border"]};
    border-top-color: {white_28};
    border-radius: {r_md}px;
    font-weight: 600;
    font-size: 9pt;
    padding: 6px 14px;
    min-height: 20px;
}}
QPushButton#kali-btn-primary-3d:hover:!disabled, QToolButton#kali-btn-primary-3d:hover:!disabled {{
    background: {t["accent_soft"]};
}}
QPushButton#kali-btn-primary-3d:pressed:!disabled, QToolButton#kali-btn-primary-3d:pressed:!disabled {{
    background: {t["accent"]};
}}
QPushButton#kali-btn-primary-3d:disabled, QToolButton#kali-btn-primary-3d:disabled {{
    color: {t["text_faint"]};
    background: {t["surface_alt"]};
    border-color: {t["border"]};
}}

/* Secondary button - subtle with border */
QPushButton#kali-btn-secondary-3d, QToolButton#kali-btn-secondary-3d {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    font-weight: 500;
    font-size: 9pt;
    padding: 6px 14px;
    min-height: 20px;
}}
QPushButton#kali-btn-secondary-3d:hover:!disabled, QToolButton#kali-btn-secondary-3d:hover:!disabled {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {border_strong};
}}
QPushButton#kali-btn-secondary-3d:disabled, QToolButton#kali-btn-secondary-3d:disabled {{
    color: {t["text_faint"]};
    background: transparent;
    border-color: {t["border"]};
}}

/* Ghost button - minimal, no border until hover */
QPushButton#kali-btn-ghost-3d, QToolButton#kali-btn-ghost-3d {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid transparent;
    border-radius: {r_md}px;
    font-weight: 500;
    font-size: 9pt;
    padding: 6px 12px;
    min-height: 20px;
}}
QPushButton#kali-btn-ghost-3d:hover:!disabled, QToolButton#kali-btn-ghost-3d:hover:!disabled {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["border"]};
}}
QPushButton#kali-btn-ghost-3d:disabled, QToolButton#kali-btn-ghost-3d:disabled {{
    color: {t["text_faint"]};
}}

/* Danger button - error tinted */
QPushButton#kali-btn-danger-3d, QToolButton#kali-btn-danger-3d {{
    color: {t["error"]};
    border: 1px solid {error_45};
    background: {error_06};
    border-radius: {r_md}px;
    font-weight: 500;
    font-size: 9pt;
    padding: 6px 14px;
    min-height: 20px;
}}
QPushButton#kali-btn-danger-3d:hover:!disabled, QToolButton#kali-btn-danger-3d:hover:!disabled {{
    background: {error_12};
    border-color: {t["error"]};
}}

/* Icon button - minimal square for icons */
QPushButton#kali-btn-icon-3d, QToolButton#kali-btn-icon-3d {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    font-size: 11pt;
    min-width: 32px;
    max-width: 32px;
    min-height: 32px;
    max-height: 32px;
    padding: 0;
}}
QPushButton#kali-btn-icon-3d:hover:!disabled, QToolButton#kali-btn-icon-3d:hover:!disabled {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {border_strong};
}}
QPushButton#kali-btn-icon-3d:disabled, QToolButton#kali-btn-icon-3d:disabled {{
    color: {t["text_faint"]};
}}

/* Navigation tabs - web TopBar style with bottom accent bar */
QPushButton#kali-nav-container {{
    background: transparent;
    border: none;
}}
QPushButton[objectName^="kali-nav-btn-"] {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    font-size: 9pt;
    font-weight: 500;
    padding: 12px 0px;
    min-height: 24px;
}}
QPushButton[objectName^="kali-nav-btn-"]:hover {{
    color: {t["text"]};
}}
QPushButton[objectName^="kali-nav-btn-"][active="true"] {{
    color: {t["text"]};
    border-bottom: 2px solid {t["accent"]};
}}

/* Brand button - clickable logo + text */
QPushButton#kali-brand-btn {{
    background: transparent;
    border: none;
    color: {t["text"]};
    font-weight: 700;
    font-size: 10pt;
    padding: 4px 8px;
    text-align: left;
}}
QPushButton#kali-brand-btn:hover {{
    background: {_rgba(t["accent"], 0.05)};
    border-radius: {r_sm}px;
}}

/* Context toggle button */
QPushButton#kali-context-toggle-btn {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    font-size: 9pt;
    font-weight: 500;
    padding: 6px 10px;
    min-height: 24px;
}}
QPushButton#kali-context-toggle-btn:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {border_strong};
}}
QPushButton#kali-context-toggle-btn[active="true"] {{
    color: {t["text"]};
    border-color: {t["accent"]};
    background: {_rgba(t["accent"], 0.08)};
}}

/* Input fields — elevated focus ring */
QLineEdit#kali-input-3d, QComboBox#kali-input-3d, QSpinBox#kali-input-3d, QDoubleSpinBox#kali-input-3d, QPlainTextEdit#kali-input-3d, QTextEdit#kali-input-3d {{
    background-color: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 6px 11px;
    min-height: 22px;
    selection-background-color: {t["selection"]};
    selection-color: {t["text"]};
    font-size: 9pt;
}}
QLineEdit#kali-input-3d:hover, QComboBox#kali-input-3d:hover, QSpinBox#kali-input-3d:hover, QDoubleSpinBox#kali-input-3d:hover {{
    border-color: {border_strong};
}}
QLineEdit#kali-input-3d:focus, QComboBox#kali-input-3d:focus, QSpinBox#kali-input-3d:focus, QDoubleSpinBox#kali-input-3d:focus,
QPlainTextEdit#kali-input-3d:focus, QTextEdit#kali-input-3d:focus {{
    border: 1px solid {t["accent"]};
    background-color: {t["surface"]};
}}

/* Status chips / badges */
QLabel#kali-chip-3d {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_pill}px;
    padding: 2px 9px;
    font-size: 8pt;
    font-weight: 500;
}}
QLabel#kali-chip-3d[state="busy"] {{
    color: {t["accent_soft"]};
    border-color: {t["accent_border"]};
    background: {accent_tint};
}}
QLabel#kali-chip-3d[state="done"] {{
    color: {t["success"]};
    border-color: {success_border};
    background: {success_tint};
}}
QLabel#kali-chip-3d[state="fail"] {{
    color: {t["error"]};
    border-color: {error_border};
    background: {error_tint};
}}
QLabel#kali-chip-3d[state="warn"] {{
    color: {t["warning"]};
    border-color: {warning_border};
    background: {warning_tint};
}}

/* Inline code blocks */
QFrame#kali-code-block-3d {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-top-color: {border_strong};
    border-radius: {r_md}px;
}}
QLabel#kali-code-block-title {{
    color: {t["text_muted"]};
    font-size: 8pt;
    font-family: {MONO_STACK};
    font-weight: 500;
}}
QFrame#kali-code-block-titlebar {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
    border-top-left-radius: {r_md}px;
    border-top-right-radius: {r_md}px;
}}
QFrame#kali-code-block-3d QTextEdit {{
    background: {t["editor_bg"]};
    border: none;
    color: {t["text"]};
    font-family: {MONO_STACK};
    font-size: 9pt;
    padding: 10px;
}}

/* Tool/Thought/Plan cards */
QFrame#kali-tool-card-3d {{
    background: {t["surface_alt"]};
    border: 1px solid {chat_tool_border};
    border-top-color: {top_bevel};
    border-radius: {r_lg}px;
}}
QFrame#kali-tool-card-3d[state="run"] {{
    border-color: {accent_45};
    background: {accent_subtle};
}}
QFrame#kali-tool-card-3d[state="done"] {{
    border-color: {success_40};
}}
QFrame#kali-tool-card-3d[state="fail"] {{
    border-color: {error_50};
    background: {error_tint};
}}

/* Typography helpers */
QLabel#kali-text-hero {{
    color: {t["text"]};
    font-size: 20pt;
    font-weight: 700;
}}
QLabel#kali-text-strong {{
    color: {t["text"]};
    font-weight: 600;
}}
QLabel#kali-text-muted {{
    color: {t["text_muted"]};
}}
QLabel#mutedLabel {{
    color: {t["text_muted"]};
}}
QLabel#kali-text-faint {{
    color: {t["text_faint"]};
    font-family: {MONO_STACK};
    font-size: 8pt;
}}
QLabel#kali-icon-muted {{
    color: {t["text_muted"]};
    font-size: 11pt;
}}

/* Small helpers used by sidebar/palette */
QFrame#kali-divider {{
    background: {t["border"]};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QListWidget#kali-list-3d {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 4px;
    outline: none;
}}
QListWidget#kali-list-3d::item {{
    padding: 8px 10px;
    border-radius: {r_sm}px;
    color: {t["text"]};
}}
QListWidget#kali-list-3d::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
}}
QListWidget#kali-list-3d::item:hover:!selected {{
    background: {t["surface_alt"]};
}}
QWidget#kali-row {{
    background: transparent;
}}

/* Command palette / quick open — flat VS Code-style floating strip */
QDialog#commandPalette, QDialog#quickOpenDialog {{
    background: transparent;
}}
QFrame#paletteSurface {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {r_lg}px;
}}
QLineEdit#paletteInput {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {t["border"]};
    border-radius: 0px;
    color: {t["text"]};
    padding: 6px 2px;
    font-size: 10pt;
}}
QLineEdit#paletteInput:focus {{
    border-bottom: 1px solid {t["accent"]};
}}
QListWidget#paletteList {{
    background: transparent;
    border: none;
    padding: 2px 0;
    outline: none;
}}
QListWidget#paletteList::item {{
    padding: 5px 8px;
    border-radius: {r_sm}px;
    color: {t["text_muted"]};
}}
QListWidget#paletteList::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
}}
QListWidget#paletteList::item:hover:!selected {{
    background: {t["surface_alt"]};
}}

/* Tool card details */
QPlainTextEdit#kali-tool-card-body {{
    background: {t["editor_bg"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    padding: 6px;
}}

/* ======================================================
   End of KALI 3D Surface System
   ====================================================== */


QMainWindow, QDialog, QMessageBox, QInputDialog {{
    font-family: {FONT_STACK};
    font-size: 10pt;
    background-color: {t["bg"]};
    color: {t["text"]};
}}

/* Root surfaces */
QMainWindow, QStackedWidget {{
    background-color: {t["bg"]};
}}
QDialog {{
    background-color: {t["bg"]};
    border: 1px solid {border_strong};
}}

/* Menu bar — slim, integrated with header */
QMenuBar {{
    background-color: {t["sidebar"]};
    color: {t["text_muted"]};
    border-bottom: 1px solid {t["border"]};
    padding: 2px 6px;
    spacing: 2px;
    font-size: 9pt;
}}
QMenuBar::item {{
    padding: 4px 8px;
    background: transparent;
    border-radius: {r_sm}px;
}}
QMenuBar::item:selected {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}

/* Context menus — elevated floating card style */
QMenu {{
    background-color: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {border_strong};
    border-radius: {r_md}px;
    padding: 6px;
    font-size: 9pt;
}}
QMenu::item {{
    padding: 7px 22px 7px 12px;
    border-radius: {r_sm}px;
    margin: 1px 0;
}}
QMenu::item:selected {{
    background-color: {t["selection"]};
    color: {t["text"]};
}}
QMenu::separator {{
    height: 1px;
    background: {t["border"]};
    margin: 5px 8px;
}}
QMenu::item:disabled {{
    color: {t["text_faint"]};
}}

/* Toolbars */
QToolBar {{
    background: {t["surface"]};
    border: none;
    spacing: 4px;
    padding: 3px;
}}
QToolButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid transparent;
    border-radius: {r_md}px;
    padding: 5px 8px;
    font-size: 9pt;
}}
QToolButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton:pressed {{
    background: {t["surface_hover"]};
}}
QToolButton:disabled {{
    color: {t["text_faint"]};
}}
QToolButton#diffViewToggle {{
    font-size: 8pt;
    padding: 2px 8px;
    border: 1px solid {t["border_subtle"]};
    border-radius: {r_sm}px;
    color: {t["text_muted"]};
}}
QToolButton#diffViewToggle:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}

/* Status bar — refined bottom strip */
QStatusBar {{
    background: {t["sidebar"]};
    color: {t["text_faint"]};
    border-top: 1px solid {t["border_subtle"]};
    min-height: {PANEL["statusbar"]}px;
    padding: 0 10px;
    font-size: 8.5pt;
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel#usageIndicator,
QStatusBar QLabel#costIndicator,
QStatusBar QLabel#modelIndicator,
QStatusBar QLabel#projectIndicator,
QStatusBar QLabel#indexIndicator,
QStatusBar QLabel#agentIndicator,
QStatusBar QLabel#cursorIndicator,
QStatusBar QLabel#indentIndicator,
QStatusBar QLabel#encodingIndicator,
QStatusBar QLabel#eolIndicator,
QStatusBar QLabel#langIndicator {{
    color: {t["text_muted"]};
    padding: 0 9px;
    font-family: {MONO_STACK};
    font-size: 8.5pt;
}}
QStatusBar QLabel#costIndicator,
QStatusBar QLabel#modelIndicator,
QStatusBar QLabel#usageIndicator,
QStatusBar QLabel#indexIndicator,
QStatusBar QLabel#agentIndicator,
QStatusBar QLabel#cursorIndicator,
QStatusBar QLabel#indentIndicator,
QStatusBar QLabel#encodingIndicator,
QStatusBar QLabel#eolIndicator,
QStatusBar QLabel#langIndicator {{
    border-left: 1px solid {t["border_subtle"]};
}}
QStatusBar QLabel#budgetIndicator {{
    color: {t["warning"]};
    background: {warning_tint};
    border-radius: {r_xs}px;
    padding: 1px 8px;
    margin: 2px 4px;
    font-size: 8pt;
    font-weight: 600;
}}
QStatusBar QLabel#budgetIndicator[state="over"] {{
    color: {t["error"]};
    background: {error_tint};
    font-weight: 600;
}}

/* Dock widgets — crisp, borderless containers with clean title strip */
QDockWidget {{
    background: {t["panel"]};
    color: {t["text_muted"]};
    font-weight: 500;
    border: none;
    titlebar-close-icon: url(none);
    titlebar-normal-icon: url(none);
}}
QDockWidget > QWidget {{
    background: {t["panel"]};
}}
QDockWidget::title {{
    background: {t["sidebar"]};
    color: {t["text_faint"]};
    padding: 8px 14px;
    border-bottom: 1px solid {t["border"]};
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.7px;
    text-transform: uppercase;
}}
QDockWidget::close-button, QDockWidget::float-button {{
    background: transparent;
    border: none;
    padding: 0;
    width: 0;
}}

/* Tree / list / table views */
QTreeView, QTreeWidget, QListView, QListWidget, QTableView, QTableWidget {{
    background-color: {t["bg"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    selection-background-color: {t["selection"]};
    selection-color: {t["text"]};
    alternate-background-color: transparent;
    show-decoration-selected: 1;
    outline: none;
    padding: 4px;
}}
QTreeView#explorerTree, QTreeWidget#flatTree, QTableWidget#flatTable {{
    border: none;
    border-radius: 0px;
    padding: 4px 2px;
}}
QScrollArea, QAbstractScrollArea {{
    background: {t["panel"]};
    border: none;
}}
QScrollArea::viewport, QAbstractScrollArea::viewport {{
    background: transparent;
}}
QTreeView::item, QTreeWidget::item, QListView::item, QListWidget::item {{
    padding: 6px 10px;
    border-radius: {r_sm}px;
    margin: 1px 2px;
}}
QTableView::item, QTableWidget::item {{
    padding: 6px 10px;
    border-bottom: 1px solid {border_45};
}}
QTreeView::item:hover, QTreeWidget::item:hover, QListView::item:hover, QListWidget::item:hover, QTableView::item:hover {{
    background: {t["surface_alt"]};
}}
QTreeView::item:selected, QTreeWidget::item:selected, QListView::item:selected, QListWidget::item:selected, QTableView::item:selected, QTableWidget::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
}}
QTreeView::branch {{
    background: transparent;
}}

/* Text editors */
QPlainTextEdit, QTextEdit {{
    background-color: {t["editor_bg"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    selection-background-color: {t["selection"]};
    selection-color: {t["text"]};
    padding: 8px;
    font-size: 10pt;
}}

/* Input fields — elevated focus ring */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QFontComboBox {{
    background-color: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 6px 11px;
    min-height: 22px;
    selection-background-color: {t["selection"]};
    selection-color: {t["text"]};
    font-size: 9pt;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QFontComboBox:hover,
QPlainTextEdit:hover, QTextEdit:hover {{
    border-color: {t["border_strong"]};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QFontComboBox:focus {{
    border: 1px solid {t["accent"]};
    background-color: {t["surface"]};
}}
QLineEdit[readOnly="true"] {{
    background-color: {t["surface_alt"]};
    color: {t["text_muted"]};
    border-color: {t["border"]};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
    padding-right: 6px;
}}
QComboBox QAbstractItemView {{
    background-color: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border_strong"]};
    border-radius: {r_sm}px;
    selection-background-color: {t["selection"]};
    padding: 4px;
    outline: none;
}}

/* Tab bar — crisp underline tabs with subtle hover pill */
QTabWidget::pane {{
    border: none;
    border-top: 1px solid {t["border"]};
    background: {t["bg"]};
}}
QTabBar {{
    background: {t["sidebar"]};
}}
QTabBar::tab {{
    background: transparent;
    color: {t["text_muted"]};
    padding: 5px 10px;
    border: none;
    border-bottom: 2px solid transparent;
    margin-right: 1px;
    font-size: 8.5pt;
    font-weight: 500;
}}
/* Editor breadcrumbs */
QWidget#breadcrumbBar {{
    background: {t["editor_bg"]};
    border-bottom: 1px solid {t["border_subtle"]};
}}
QLabel#breadcrumbSegment {{
    color: {t["text_muted"]};
    font-size: 8pt;
    padding: 0 2px;
}}
QLabel#breadcrumbFile {{
    color: {t["text"]};
    font-size: 8pt;
    font-weight: 500;
    padding: 0 2px;
}}

/* Editor tabs sit on the editor surface, like VS Code */
QTabWidget#editorTabs::pane, QTabWidget#editorTabsB::pane, QTabWidget#editorTabsC::pane, QTabWidget#editorTabsD::pane {{
    border: none;
    background: {t["editor_bg"]};
}}
QTabWidget#editorTabs QTabBar, QTabWidget#editorTabsB QTabBar, QTabWidget#editorTabsC QTabBar, QTabWidget#editorTabsD QTabBar {{
    background: {t["sidebar"]};
}}
QTabWidget#editorTabs QTabBar::tab, QTabWidget#editorTabsB QTabBar::tab, QTabWidget#editorTabsC QTabBar::tab, QTabWidget#editorTabsD QTabBar::tab {{
    background: {t["sidebar"]};
    color: {t["text_muted"]};
    border: none;
    border-top: 1px solid transparent;
    padding: 6px 12px 5px 12px;
}}
QTabWidget#editorTabs QTabBar::tab:hover:!selected, QTabWidget#editorTabsB QTabBar::tab:hover:!selected, QTabWidget#editorTabsC QTabBar::tab:hover:!selected {{
    color: {t["text"]};
}}
QTabBar#editorTabBar::tab:selected {{
    background: {t["editor_bg"]};
}}
QTabWidget#editorTabs QTabBar::tab:selected, QTabWidget#editorTabsB QTabBar::tab:selected, QTabWidget#editorTabsC QTabBar::tab:selected, QTabWidget#editorTabsD QTabBar::tab:selected {{
    background: {t["editor_bg"]};
    color: {t["text"]};
    border-top: 1px solid {t["border"]};
    font-weight: 600;
}}
QTabBar::tab:hover:!selected {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QTabBar::close-button {{
    image: none;
    background: transparent;
    width: 16px;
    height: 16px;
    padding: 2px;
}}
QTabBar::close-button:hover {{
    background: {t["error_soft"]};
    border-radius: {r_xs}px;
}}

/* Buttons — default, primary, secondary, danger */
QPushButton {{
    background: {t["surface_hover"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    padding: 6px 14px;
    border-radius: {r_md}px;
    font-weight: 500;
    font-size: 9pt;
    min-height: 20px;
}}
QPushButton:hover {{
    background: {t["surface_hover"]};
    border-color: {t["border_strong"]};
}}
QPushButton:pressed {{
    background: {t["surface"]};
    border-top-color: {t["border"]};
}}
QPushButton:focus, QToolButton:focus {{
    border-color: {t["accent"]};
}}
QPushButton:disabled {{
    color: {t["text_faint"]};
    background-color: {t["surface"]};
    border-color: {t["border"]};
}}
QPushButton[secondary="true"] {{
    background-color: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    font-weight: 500;
}}
QPushButton[secondary="true"]:hover {{
    background-color: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["border_strong"]};
}}
QPushButton[primary="true"] {{
    background: {t["accent_soft"]};
    color: {primary_fg};
    border: 1px solid {t["accent_border"]};
    border-top-color: {white_28};
    font-weight: 600;
}}
QPushButton[primary="true"]:hover {{
    background: {t["accent_soft"]};
}}
QPushButton[primary="true"]:disabled {{
    background-color: {t["surface_alt"]};
    color: {t["text_faint"]};
    border-color: {t["border"]};
}}
QPushButton[danger="true"] {{
    color: {t["error"]};
    border: 1px solid {error_45};
    background: {error_06};
    font-weight: 500;
}}
QPushButton[danger="true"]:hover {{
    background: {error_tint};
    border-color: {t["error"]};
}}

/* Splitter handles — hairline dividers */
QSplitter::handle {{
    background-color: {t["border"]};
}}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QSplitter::handle:hover {{
    background-color: {t["accent"]};
}}

/* Scrollbars — minimal, subtle */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {t["border_strong"]};
    border-radius: 4px;
    min-height: 28px;
    margin: 2px;
}}
QScrollBar::handle:vertical:hover {{
    background: {t["text_faint"]};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {t["border_strong"]};
    border-radius: 4px;
    min-width: 28px;
    margin: 2px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {t["text_faint"]};
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0px; width: 0px; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* Table header */
QHeaderView::section {{
    background-color: {t["surface_alt"]};
    color: {t["text_faint"]};
    padding: 6px 10px;
    border: none;
    border-bottom: 1px solid {t["border"]};
    font-weight: 600;
    font-size: 8pt;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}

/* Group box — modern beveled card */
QGroupBox {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {r_lg}px;
    margin-top: 14px;
    padding: 18px 14px 14px 14px;
    font-weight: 600;
    font-size: 9pt;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 8px;
    color: {t["text_muted"]};
    background: {t["bg"]};
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}

/* Tooltips */
QToolTip {{
    background-color: {t["surface_hover"]};
    color: {t["text"]};
    border: 1px solid {t["border_strong"]};
    padding: 5px 9px;
    border-radius: {r_sm}px;
    font-size: 8pt;
}}

/* Checkboxes */
QCheckBox {{
    spacing: 8px;
    color: {t["text"]};
    font-size: 9pt;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: {r_xs}px;
    border: 1px solid {t["border_strong"]};
    background: {t["surface"]};
}}
QCheckBox::indicator:hover {{
    border-color: {t["accent"]};
}}
QCheckBox::indicator:checked {{
    background: {t["accent"]};
    border-color: {t["accent"]};
}}

/* Radio buttons */
QRadioButton {{
    spacing: 8px;
    color: {t["text"]};
    font-size: 9pt;
}}
QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 8px;
    border: 1px solid {t["border_strong"]};
    background: {t["surface"]};
}}
QRadioButton::indicator:checked {{
    background: {t["accent"]};
    border: 4px solid {t["surface"]};
    outline: 1px solid {t["accent"]};
}}

/* Progress bar */
QProgressBar {{
    background: {t["surface_alt"]};
    color: transparent;
    border: none;
    border-radius: 3px;
    min-height: 6px;
    max-height: 6px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: {t["accent"]};
    border-radius: 3px;
}}

/* ======================================================
   Frameless titlebar — Cursor-style window chrome
   ====================================================== */
QFrame#kali-titlebar {{
    background: {t["sidebar"]};
    border: none;
    border-bottom: 1px solid {t["border"]};
    min-height: 32px;
    max-height: 32px;
}}
QLabel#kali-title-icon {{
    background: {t["accent"]};
    color: {primary_fg};
    border-radius: {r_xs}px;
    font-weight: 700;
    font-size: 10pt;
    qproperty-alignment: AlignCenter;
}}
QLabel#kali-title-label {{
    color: {t["text_muted"]};
    font-size: 9.5pt;
    font-weight: 500;
    letter-spacing: 0.3px;
}}
QLabel#kali-brand-logo {{
    background: transparent;
    border: none;
    padding: 0px;
}}
QWidget#titlebarLeft, QWidget#titlebarRight {{
    background: transparent;
}}
QToolButton#kali-win-btn {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-radius: {r_xs}px;
    font-size: 11pt;
    font-weight: 600;
}}
QToolButton#kali-win-btn:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton#kali-win-close {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-radius: {r_xs}px;
    font-size: 11pt;
    font-weight: 600;
}}
QToolButton#kali-win-close:hover {{
    background: {t["error"]};
    color: #ffffff;
}}

/* Shell container holds titlebar + workspace stack */
QWidget#shellContainer {{
    background: {t["bg"]};
}}

/* ======================================================
   KALI shell chrome
   ====================================================== */

/* Header toolbar */
QToolBar#appHeaderBar {{
    background: {t["surface"]};
    border: none;
    border-bottom: 1px solid {t["border_strong"]};
    padding: 0 6px;
    spacing: 0;
    min-height: {PANEL["toolbar"]}px;
}}
QFrame#appHeader {{
    background: transparent;
    border: none;
}}

/* Context sidebar */
QWidget#contextSidebar {{
    background: {t["panel"]};
    border-right: 1px solid {t["border"]};
}}
QWidget#contextBody {{
    background: {t["panel"]};
}}
QFrame#contextCard, QFrame#panelCard, QFrame#settingsCard {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {r_lg}px;
}}
QPushButton#contextFile {{
    text-align: left;
    padding: 6px 10px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    border-radius: {r_sm}px;
}}

/* Panel toolbars & filter bars */
QWidget#panelToolbar, QWidget#terminalSessionBar, QWidget#find_bar {{
    background: {t["surface"]};
    border-bottom: 1px solid {t["border"]};
}}
QWidget#explorerFilterBar {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QWidget#terminalInputRow {{
    background: {t["sidebar"]};
    border-top: 1px solid {t["border"]};
}}

/* Banner chips */
QFrame#kiloBanner {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
}}
QFrame#kiloBanner[state="warn"] {{ border-color: {t["warning"]}; }}
QFrame#kiloBanner[state="error"] {{ border-color: {t["error"]}; }}
QFrame#kiloBanner[state="ok"] {{ border-color: {t["success"]}; }}

/* Tool, Thought & Plan cards */
QFrame#toolCard {{
    background: {t["surface_alt"]};
    border: 1px solid {t["chat_tool_border"]};
    border-top-color: {top_bevel};
    border-radius: {r_md}px;
}}
QFrame#toolCard[state="run"] {{
    border-color: {accent_45};
    background: {accent_subtle};
}}
QFrame#toolCard[state="done"] {{
    border-color: {success_40};
}}
QFrame#toolCard[state="fail"] {{
    border-color: {error_50};
    background: {error_tint};
}}
QFrame#thoughtCard {{
    background: {t["surface_alt"]};
    border: 1px solid {accent_32};
    border-top-color: {top_bevel};
    border-radius: {r_md}px;
}}
QLabel#toolCardBadge {{
    color: {t["accent_soft"]};
    font-size: 9pt;
    font-weight: 700;
}}
QLabel#toolCardTitle {{
    color: {t["text"]};
    font-size: 9pt;
    font-weight: 600;
}}
QLabel#toolCardPreview {{
    color: {t["text_faint"]};
    font-family: {MONO_STACK};
    font-size: 8pt;
}}
QPlainTextEdit#toolCardBody {{
    background: {t["editor_bg"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    padding: 6px;
}}

/* Plan card */
QFrame#planCard {{
    background: {t["surface_alt"]};
    border: 1px solid {t["accent_border"]};
    border-top-color: {top_bevel_strong};
    border-radius: {r_md}px;
}}
QLabel#planStepRow {{
    color: {t["text_muted"]};
    font-size: 9pt;
    padding: 1px 0;
}}

/* Chat starters, context chips & inline code actions */
QPushButton#starterBtn {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {r_md}px;
    padding: 7px 12px;
    text-align: left;
    font-size: 9pt;
    font-weight: 500;
}}
QPushButton#starterBtn:hover {{
    background: {t["surface_hover"]};
    border-color: {t["accent_border"]};
}}
QPushButton#contextChip {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
    border: 1px solid {t["accent_border"]};
    border-radius: {r_sm}px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 500;
}}
QPushButton#contextChip:hover {{
    background: {error_tint};
    color: {t["error"]};
    border-color: {error_45};
}}
QPushButton#codeBlockBtn {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_xs}px;
    padding: 2px 7px;
    font-size: 8pt;
    min-height: 16px;
}}
QPushButton#codeBlockBtn:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
    border-color: {t["border_strong"]};
}}

/* Compact action buttons */
QToolButton#compactAction {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 3px 8px;
    font-size: 8pt;
    font-weight: 500;
}}
QToolButton#compactAction:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
    border-color: {t["border_strong"]};
}}
QPushButton#compactButton {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 4px 10px;
    font-size: 8pt;
    font-weight: 500;
    min-height: 18px;
}}
QPushButton#compactButton:hover {{
    background: {t["surface_hover"]};
    border-color: {t["border_strong"]};
}}
QPushButton#compactButton[primary="true"] {{
    background: {t["accent_soft"]};
    color: {primary_fg};
    border: 1px solid {t["accent_border"]};
    border-top-color: {white_28};
    font-weight: 600;
}}
QPushButton#compactButton[primary="true"]:hover {{
    background: {t["accent_soft"]};
}}
QPushButton#compactButton[secondary="true"] {{
    background: transparent;
    color: {t["text_muted"]};
    border-color: {t["border"]};
}}
QPushButton#compactButton[secondary="true"]:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["border_strong"]};
}}
QPushButton#compactButton[danger="true"] {{
    color: {t["error"]};
    border-color: {error_45};
    background: {error_06};
}}
QPushButton#compactButton[danger="true"]:hover {{
    background: {error_tint};
    border-color: {t["error"]};
}}

/* Brand identity */
QLabel#brandMark {{
    background: {t["accent"]};
    color: {primary_fg};
    border-radius: {r_sm}px;
    font-weight: 700;
    font-size: 11pt;
    min-width: 26px;
    min-height: 26px;
    max-width: 26px;
    max-height: 26px;
    qproperty-alignment: AlignCenter;
}}
QLabel#brandWord {{
    font-size: 11pt;
    font-weight: 700;
    letter-spacing: 0.8px;
    color: {t["text"]};
}}

/* Header pills */
QToolButton#headerPill {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 4px 10px;
    font-size: 8pt;
    font-weight: 500;
}}
QToolButton#headerPill:hover {{
    border-color: {t["border_strong"]};
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QComboBox#headerPill {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 3px 8px;
    min-height: 18px;
    font-size: 8pt;
    font-weight: 500;
}}
QComboBox#headerPill:hover {{
    border-color: {t["border_strong"]};
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QComboBox#headerPill:focus {{
    border-color: {t["accent"]};
    color: {t["text"]};
}}

/* Terminal tabs sit on the panel surface, like VS Code */
QTabWidget#terminalTabs {{
    background: {t["sidebar"]};
}}
QTabWidget#terminalTabs QTabBar::tab {{
    padding: 4px 10px;
    font-size: 8.5pt;
}}

/* Terminal & Output surfaces */
QPlainTextEdit#terminalOutput {{
    background: {t["terminal_bg"]};
    color: {t["terminal_fg"]};
    border: none;
    border-radius: 0px;
    padding: 8px 12px;
    font-family: {MONO_STACK};
    font-size: 10pt;
    selection-background-color: {t["selection"]};
}}
QLabel#terminalPrompt {{
    color: {t["accent"]};
    font-family: {MONO_STACK};
    font-weight: 700;
    font-size: 10pt;
    padding: 0 4px;
}}
QLineEdit#terminalInput {{
    background: transparent;
    border: none;
    color: {t["terminal_fg"]};
    font-family: {MONO_STACK};
    font-size: 10pt;
    padding: 4px 6px;
}}
QPlainTextEdit#outputLog {{
    background: {t["terminal_bg"]};
    color: {t["text_muted"]};
    border: none;
    border-radius: 0px;
    padding: 8px 12px;
    font-family: {MONO_STACK};
    font-size: 9pt;
    selection-background-color: {t["selection"]};
}}

/* Search bar — centred omnibox */
QLineEdit#searchBar {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 5px 12px;
    min-height: 22px;
    font-size: 9pt;
}}
QLineEdit#searchBar:hover {{
    border-color: {t["border_strong"]};
    color: {t["text"]};
    background: {t["surface_hover"]};
}}
QLineEdit#searchBar:focus {{
    border-color: {t["accent"]};
    background: {t["surface"]};
    color: {t["text"]};
}}

/* Status chips & badges */
QLabel#chip {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 3px 9px;
    font-size: 8pt;
    font-weight: 500;
}}
QLabel#chip[state="busy"] {{
    color: {t["accent_soft"]};
    border-color: {t["accent_border"]};
    background: {accent_tint};
}}
QLabel#chip[state="done"] {{
    color: {t["success"]};
    border-color: {success_45};
    background: {success_tint};
}}
QLabel#chip[state="fail"] {{
    color: {t["error"]};
    border-color: {error_45};
    background: {error_tint};
}}
QLabel#chip[state="warn"] {{
    color: {t["warning"]};
    border-color: {warning_45};
    background: {warning_tint};
}}
QLabel#healthChip {{
    font-size: 8pt;
    padding: 0 6px;
}}
QLabel#healthChip[state="healthy"] {{ color: {t["health_healthy"]}; }}
QLabel#healthChip[state="unhealthy"] {{ color: {t["health_unhealthy"]}; }}
QLabel#healthChip[state="checking"] {{ color: {t["warning"]}; }}

/* Header icon buttons */
QToolButton#headerIcon {{
    background: transparent;
    border: 1px solid transparent;
    color: {t["text_faint"]};
    font-size: 11pt;
    padding: 4px 7px;
    border-radius: {r_sm}px;
}}
QToolButton#headerIcon:hover {{
    color: {t["text"]};
    background: {t["surface_alt"]};
    border-color: {t["border"]};
}}

/* ======================================================
   Navigation rail — left icon strip
   ====================================================== */
QToolBar#navRail {{
    background: {t["sidebar"]};
    border: none;
    border-right: 1px solid {t["border"]};
    padding: 4px 4px;
    spacing: 4px;
}}
QToolButton#railButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 0px;
    font-size: 11pt;
    font-weight: 500;
}}
QToolButton#railButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["border"]};
}}
QToolButton#railButton:pressed {{
    background: {t["surface_hover"]};
}}
QToolButton#railButton:checked {{
    background: {accent_subtle};
    color: {t["text"]};
    border-left: 2px solid {t["accent"]};
    border-radius: 0px;
    padding-left: 2px;
    font-weight: 600;
}}
QToolButton#railButton:focus {{
    border: 1px solid {t["accent_border"]};
    border-radius: {r_sm}px;
}}
QFrame#railSeparator {{
    background: {t["border"]};
    border: none;
}}
QLabel#railBadge {{
    background: {t["accent"]};
    color: #ffffff;
    border-radius: 8px;
    font-size: 8pt;
    font-weight: 700;
    padding: 0px;
}}

/* ======================================================
   Typography helpers
   ====================================================== */
QLabel#panelTitle {{
    color: {t["text_faint"]};
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.7px;
    text-transform: uppercase;
}}
QLabel#emptyState {{
    color: {t["text_faint"]};
    font-size: 9pt;
    line-height: 1.5;
}}
QLabel#emptyHero {{
    color: {t["text"]};
    font-size: 12pt;
    font-weight: 600;
}}
QLabel#emptySub {{
    color: {t["text_muted"]};
    font-size: 9pt;
    line-height: 1.5;
}}
QLabel#shortcutChip {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_xs}px;
    padding: 2px 7px;
    font-family: {MONO_STACK};
    font-size: 8pt;
}}
QLabel#contextKey {{
    color: {t["text_faint"]};
    font-size: 7pt;
    font-weight: 600;
    letter-spacing: 0.6px;
    text-transform: uppercase;
}}
QLabel#contextValue {{
    color: {t["text"]};
    font-size: 9pt;
}}
QLabel#contextSubtitle {{
    color: {t["text_muted"]};
    font-size: 8pt;
}}
QLabel#contextNote {{
    color: {t["text_muted"]};
    font-size: 8pt;
    padding: 9px 11px;
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
}}

/* Cards */
QFrame#emptyStateCard, QFrame#welcomeCard {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {r_lg}px;
}}
QFrame#resultCard, QFrame#taskCard, QFrame#approvalCard {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {r_lg}px;
}}
QFrame#taskCard {{
    border-color: {accent_45};
    background: {accent_subtle};
}}
QFrame#resultCard {{
    border-color: {success_42};
}}
QFrame#approvalCard {{
    border: 1px solid {warning_55};
    background: {t["surface"]};
}}
QLabel#taskDot {{
    color: {t["accent"]};
    font-size: 9pt;
}}
QLabel#taskTitleLabel {{
    color: {t["text"]};
    font-weight: 600;
    font-size: 10pt;
}}
QLabel#taskMeta {{
    color: {t["text_muted"]};
    font-size: 8pt;
}}
QLabel#resultCheck {{
    color: {t["success"]};
    font-size: 11pt;
    font-weight: 700;
}}
QLabel#resultTitle {{
    color: {t["text"]};
    font-weight: 600;
    font-size: 10pt;
}}
QLabel#approvalIcon {{
    color: {t["warning"]};
    font-size: 13pt;
}}
QLabel#approvalTitle {{
    font-weight: 600;
    color: {t["warning"]};
    font-size: 10pt;
}}

/* Activity rows */
QFrame#activityRow {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-top-color: {top_bevel};
    border-radius: {r_md}px;
}}
QLabel#activityTitle {{
    color: {t["text"]};
    font-weight: 500;
    font-size: 9pt;
}}
QLabel#activityDetail {{
    color: {t["text_muted"]};
    font-size: 8pt;
}}
QLabel#activityTime {{
    color: {t["text_faint"]};
    font-family: {MONO_STACK};
    font-size: 8pt;
    background: {t["surface_alt"]};
    border-radius: {r_xs}px;
    padding: 1px 6px;
}}

/* ======================================================
   Chat / AI panel
   ====================================================== */
QWidget#chatComposerWrapper {{
    background: transparent;
    border: none;
}}
QFrame#chatComposer {{
    background: {t.get("chat_composer_bg", t["surface"])};
    border: 1px solid {t["border"]};
    border-top-color: {white_12 if not is_light else t["border_strong"]};
    border-radius: {r_lg}px;
}}
QFrame#chatComposer:focus-within {{
    border-color: {t["accent"]};
}}
QWidget#chatDetailsPanel {{
    background: transparent;
    border-top: 1px solid {t["border"]};
}}
QScrollArea#chatScroll, QScrollArea#chatScroll::viewport, QWidget#chatBody {{
    background: {t["bg"]};
    border: none;
}}
QPlainTextEdit#chatInput {{
    background: transparent;
    border: none;
    padding: 8px 6px;
    selection-background-color: {t["selection"]};
    font-size: 10pt;
    line-height: 1.5;
}}
QLabel#chatHint {{
    color: {t["text_faint"]};
    font-size: 8pt;
}}

/* Message rows & avatars */
QFrame#messageRow {{
    background: transparent;
    border: none;
}}
QLabel#msgAvatar {{
    border-radius: 12px;
    font-size: 8.5pt;
    font-weight: 700;
}}
QLabel#msgAvatar[kind="user"] {{
    background: {accent_tint};
    color: {t["accent_soft"]};
    border: 1px solid {accent_35};
}}
QLabel#msgAvatar[kind="assistant"] {{
    background: {success_tint};
    color: {t["success"]};
    border: 1px solid {success_35};
}}
QLabel#msgAvatar[kind="tool"] {{
    background: {muted_tint};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
}}
QLabel#msgAvatar[kind="error"] {{
    background: {error_tint};
    color: {t["error"]};
    border: 1px solid {error_35};
}}

QFrame#messageBubble {{
    border-radius: {r_lg}px;
    border: 1px solid transparent;
}}
QFrame#messageBubble[kind="user"] {{
    background: {t["chat_user_bg"]};
    border-color: {t["chat_user_border"]};
}}
QFrame#messageBubble[kind="assistant"] {{
    background: transparent;
    border-color: transparent;
}}
QFrame#messageBubble[kind="tool"] {{
    background: {t["chat_tool_bg"]};
    border-color: {t["chat_tool_border"]};
    border-radius: {r_sm}px;
}}
QFrame#messageBubble[kind="error"] {{
    background: {error_tint};
    border-color: {error_55};
}}

QLabel#messageAuthor {{
    color: {t["text_faint"]};
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.4px;
    text-transform: uppercase;
}}
QLabel#messageTime {{
    color: {t["text_faint"]};
    font-size: 8pt;
    font-family: {MONO_STACK};
}}
QLabel#messageBody {{
    color: {t["text"]};
    font-size: 10pt;
    line-height: 1.6;
}}
QLabel#toolSummary {{
    color: {t["text_muted"]};
    font-size: 8pt;
    font-family: {MONO_STACK};
}}

/* Inline code blocks */
QFrame#codeBlock {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {r_md}px;
}}
QLabel#codeBlockTitle {{
    color: {t["text_muted"]};
    font-size: 8pt;
    font-family: {MONO_STACK};
    font-weight: 500;
}}
QFrame#codeBlockTitleBar {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
    border-top-left-radius: {r_md}px;
    border-top-right-radius: {r_md}px;
}}
QFrame#codeBlock QTextEdit {{
    background: {t["editor_bg"]};
    border: none;
    color: {t["text"]};
    font-family: {MONO_STACK};
    font-size: 9pt;
    padding: 10px;
}}

/* Activity state borders */
QFrame#activityRow[state="run"] {{ border-color: {accent_45}; }}
QFrame#activityRow[state="done"] {{ border-color: {success_40}; }}
QFrame#activityRow[state="fail"] {{ border-color: {error_50}; }}
QFrame#activityRow[state="wait"] {{ border-color: {warning_50}; }}

/* ======================================================
   Context sidebar extras
   ====================================================== */
QLabel#contextIconBadge {{
    color: {t["accent_soft"]};
    background: {accent_subtle};
    border: 1px solid {accent_25};
    border-radius: {r_sm}px;
    font-size: 11pt;
    min-width: 26px;
    max-width: 26px;
    min-height: 26px;
    max-height: 26px;
    qproperty-alignment: AlignCenter;
}}
QFrame#contextDivider {{
    color: {t["border"]};
    background: {t["border"]};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QWidget#contextRow {{ background: transparent; }}

/* ======================================================
   Settings workspace & Dialogs
   ====================================================== */
QListWidget#settingsNavigation {{
    background: transparent;
    border: none;
    padding: 4px 0;
}}
QListWidget#settingsNavigation::item {{
    padding: 7px 12px;
    border-radius: {r_sm}px;
    border-left: 2px solid transparent;
    margin: 1px 0;
    font-size: 9pt;
    font-weight: 500;
    color: {t["text_muted"]};
}}
QListWidget#settingsNavigation::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
    font-weight: 600;
    border-left: 2px solid {t["accent"]};
}}
QListWidget#settingsNavigation::item:hover:!selected {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QListWidget#mcpServerList {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 4px;
    outline: none;
}}
QListWidget#mcpServerList::item {{
    padding: 6px 10px;
    border-radius: {r_sm}px;
    color: {t["text_muted"]};
}}
QListWidget#mcpServerList::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
}}
QListWidget#mcpServerList::item:hover:!selected {{
    background: {t["surface_alt"]};
}}
QLabel#settingsHeading {{
    font-size: 13pt;
    font-weight: 700;
    color: {t["text"]};
    padding-bottom: 2px;
}}
QLabel#dialogTitle {{
    font-size: 12pt;
    font-weight: 700;
    color: {t["text"]};
}}
QLabel#mutedLabel {{
    color: {t["text_muted"]};
    font-size: 9pt;
}}
QLabel#branchBadge {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
    border: 1px solid {accent_30};
    border-radius: {r_sm}px;
    padding: 3px 9px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    font-weight: 600;
}}
QFrame#settingsPage {{
    background: transparent;
}}
QFrame#dialogHeader {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
/* paletteInput/paletteList styles live with the palette block above;
   the old boxed variants were removed to avoid overriding the flat theme. */

/* ======================================================
   Chat-first shell polish
   ====================================================== */
/* Chat canvas: recessed stage for the message feed */
QWidget#kali-chat-canvas {{
    background: {surface_recessed};
    border: none;
}}
QScrollArea#kali-well-3d {{
    border: none;
}}

/* Composer: dense input, quiet accent on focus */
QPlainTextEdit#kali-input-3d {{
    font-size: 10pt;
    padding: 7px 11px;
    border-radius: {r_md}px;
    background-color: {surface_raised};
}}
QPlainTextEdit#kali-input-3d:focus {{
    border: 1px solid {t["accent"]};
    background-color: {surface_raised};
}}

QPushButton#kali-btn-primary-3d, QToolButton#kali-btn-primary-3d {{
    padding: 7px 18px;
}}

/* ======================================================
   Sessions sidebar (agent page)
   ====================================================== */
QWidget#sessionsSidebar {{
    background: {t["sidebar"]};
    border-right: 1px solid {t["border"]};
}}
QLabel#sessionsHeader {{
    color: {t["text"]};
    font-size: 10.5pt;
    font-weight: 600;
    padding: 0;
}}
QLabel#sessionsCount {{
    color: {t["text_faint"]};
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-radius: {r_pill}px;
    padding: 0px 6px;
    font-size: 7.5pt;
    font-weight: 700;
    min-height: 14px;
}}
QPushButton#sessionsNewButton {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {r_sm}px;
    padding: 4px 10px;
    text-align: left;
    font-size: 9pt;
    font-weight: 500;
}}
QPushButton#sessionsNewButton:hover:!disabled {{
    background: {t["surface_hover"]};
    border-color: {t["border_strong"]};
}}
QPushButton#sessionsNewButton:pressed:!disabled {{
    background: {t["surface"]};
}}
QPushButton#sessionsNewButton:disabled {{
    color: {t["text_faint"]};
    background: {t["surface"]};
    border-color: {t["border"]};
}}
QLineEdit#sessionsSearch {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 3px 8px;
    min-height: 18px;
    font-size: 9pt;
}}
QLineEdit#sessionsSearch:hover {{
    border-color: {t["border_strong"]};
}}
QLineEdit#sessionsSearch:focus {{
    border-color: {t["accent"]};
    background: {t["surface"]};
}}
QWidget#sessionsScroll {{
    background: transparent;
    border: none;
}}
QLabel#sessionsSectionLabel {{
    color: {t["text_faint"]};
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.8px;
    text-transform: uppercase;
    padding: 4px 2px 0;
}}
QWidget#sessionRow {{
    background: transparent;
    border-radius: {r_sm}px;
}}
QWidget#sessionRow[hovered="true"] {{
    background: {t["surface_alt"]};
}}
QWidget#sessionRow[active="true"] {{
    background: {accent_subtle};
}}
QFrame#sessionAccent {{
    background: transparent;
    border: none;
}}
QWidget#sessionRow[active="true"] QFrame#sessionAccent {{
    background: {t["accent"]};
}}
QLabel#sessionTitle {{
    color: {t["text_muted"]};
    font-size: 9.5pt;
    font-weight: 500;
}}
QLabel#sessionMeta {{
    color: {t["text_faint"]};
    font-size: 7.5pt;
}}
QWidget#sessionRow[active="true"] QLabel#sessionTitle {{
    color: {t["text"]};
    font-weight: 600;
}}
QWidget#sessionRow[active="true"] QLabel#sessionMeta {{
    color: {t["text_muted"]};
}}
QToolButton#sessionAction {{
    background: transparent;
    color: {t["text_faint"]};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 0px 3px;
    font-size: 7.5pt;
}}
QToolButton#sessionAction:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
    border-color: {t["border"]};
}}
QLabel#sessionsEmptyLabel {{
    color: {t["text_muted"]};
    font-size: 9pt;
    padding: 16px 12px;
}}
QPushButton#sessionsEmptyAction {{
    background: transparent;
    color: {t["accent_soft"]};
    border: 1px solid {t["accent_border"]};
    border-radius: {r_sm}px;
    padding: 4px 10px;
    font-size: 9pt;
    font-weight: 600;
}}
QPushButton#sessionsEmptyAction:hover {{
    background: {accent_subtle};
}}
QLabel#sessionsFooterLabel {{
    color: {t["text_faint"]};
    font-size: 7.5pt;
}}
QLabel#sessionsVersion {{
    color: {t["text_faint"]};
    font-family: {MONO_STACK};
    font-size: 7.5pt;
}}
QToolButton#sessionsToolButton {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {r_sm}px;
    padding: 1px 4px;
    font-size: 9.5pt;
}}
QToolButton#sessionsToolButton:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QToolButton#sessionsToolButton:disabled {{
    color: {t["border"]};
}}

/* ======================================================
   Explorer action bar (VS Code-style header buttons)
   ====================================================== */
QWidget#explorerActionBar {{
    background: {t["sidebar"]};
}}
QToolButton#explorerActionButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 2px 6px;
    font-size: 9.5pt;
}}
QToolButton#explorerActionButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["border"]};
}}

/* ======================================================
   Explorer header: section caption + workspace switcher
   ====================================================== */
QFrame#explorerHeader {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QLabel#explorerSectionLabel {{
    color: {t["text_muted"]};
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 1px;
}}
QFrame#explorerWorkspaceRow {{
    background: transparent;
    border-radius: {r_sm}px;
}}
QFrame#explorerWorkspaceRow:hover {{
    background: {t["surface_alt"]};
}}
QLabel#explorerWorkspaceName {{
    color: {t["text"]};
    font-size: 10.5pt;
    font-weight: 600;
}}

/* ======================================================
   Explorer empty state (no project open)
   ====================================================== */
QFrame#explorerEmpty {{
    background: {t["sidebar"]};
}}
QLabel#explorerEmptyTitle {{
    color: {t["text"]};
    font-size: 11pt;
    font-weight: 700;
}}
QLabel#explorerEmptyHint {{
    color: {t["text_muted"]};
    font-size: 9pt;
}}
QPushButton#explorerEmptyButton {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 5px 12px;
    font-size: 9pt;
    font-weight: 600;
}}
QPushButton#explorerEmptyButton:hover {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
    border-color: {accent_25};
}}
QLineEdit#explorerInlineEdit {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["accent"]};
    border-radius: {r_xs if "xs" in RADIUS else r_sm}px;
    padding: 1px 4px;
    font-size: 9.5pt;
    selection-background-color: {accent_subtle};
}}

/* ======================================================
   Unified Explorer panel: header + Files/Search/Git tabs
   ====================================================== */
QWidget#explorerPanel {{
    background: {t["sidebar"]};
}}
QWidget#explorerPanelHeader {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QLabel#panelTitle {{
    color: {t["text"]};
    font-size: 10.5pt;
    font-weight: 700;
}}
QWidget#explorerTabRow {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QToolButton#explorerTabButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid transparent;
    border-bottom: 2px solid transparent;
    border-radius: {r_sm}px;
    padding: 4px 14px;
    min-width: 36px;
    min-height: 24px;
    font-size: 10pt;
    font-weight: 600;
}}
QToolButton#explorerTabButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton#explorerTabButton:checked {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
    border-color: {accent_25};
    border-bottom-color: {t["accent"]};
}}

/* ======================================================
   Kilo sidebar: project selector + stacked sections
   ====================================================== */
QWidget#kiloSidebar {{
    background: {t["sidebar"]};
    border-right: 1px solid {t["border"]};
}}
/* VS Code-style activity strip on the left edge of the sidebar rail */
QWidget#kiloSidebarIcons {{
    background: {t["sidebar"]};
    border-right: 1px solid {t["border_subtle"]};
}}
QWidget#kiloSidebarPages {{
    background: {t["sidebar"]};
}}
QToolButton#kiloSidebarIcon {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-left: 2px solid transparent;
    border-radius: 0;
    padding: 0;
    font-size: 12pt;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
}}
QToolButton#kiloSidebarIcon:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton#kiloSidebarIcon:checked {{
    background: {accent_subtle};
    color: {t["text"]};
    border-left: 2px solid {t["accent"]};
}}
QSplitter#kiloSidebarSplitter {{
    background: {t["sidebar"]};
    border: none;
}}
QSplitter#kiloSidebarSplitter::handle {{
    background: {t["border"]};
    height: 3px;
}}
QSplitter#kiloSidebarSplitter::handle:hover {{
    background: {t["accent"]};
}}

/* Plan sidebar (left rail alternate view) */
QWidget#planSidebar {{
    background: {t["sidebar"]};
}}
QFrame#planStepRow {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border_subtle"]};
    border-radius: {r_sm}px;
}}
QFrame#planStepRow[state="in_progress"], QFrame#planStepRow[state="running"] {{
    border-color: {accent_45};
    background: {accent_subtle};
}}
QFrame#planStepRow[state="completed"], QFrame#planStepRow[state="done"] {{
    border-color: {success_40};
}}

/* Plan sidebar page (Explorer dock) */
QWidget#sidebarPlanPanel, QWidget#sidebarPlanHeader, QWidget#sidebarPlanFooter,
QWidget#sidebarPlanSteps, QScrollArea#sidebarPlanScroll {{
    background: {t["sidebar"]};
    border: none;
}}
QLabel#sidebarPlanTitle {{
    color: {t["text"]};
    font-size: 10pt;
    font-weight: 600;
}}
QLabel#sidebarPlanProgress {{
    color: {t["text_faint"]};
    font-size: 8pt;
    font-weight: 600;
}}
QLabel#sidebarPlanEmpty {{
    color: {t["text_faint"]};
    font-size: 9pt;
    padding: 18px 10px;
}}
QLabel#sidebarPlanStepNum {{
    color: {t["text_muted"]};
    font-size: 9pt;
    font-weight: 600;
}}
QLabel#sidebarPlanStepText {{
    color: {t["text"]};
    font-size: 9.5pt;
}}
QFrame#sidebarPlanStepRow {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border_subtle"]};
    border-radius: {r_sm}px;
}}
QFrame#sidebarPlanStepRow[state="in_progress"], QFrame#sidebarPlanStepRow[state="running"] {{
    border-color: {accent_45};
    background: {accent_subtle};
}}
QFrame#sidebarPlanStepRow[state="completed"], QFrame#sidebarPlanStepRow[state="done"] {{
    border-color: {success_40};
}}
QProgressBar#sidebarPlanBar {{
    background: {t["surface_alt"]};
    border: none;
    border-radius: 2px;
    margin: 0px 12px 4px 12px;
    max-height: 4px;
}}
QProgressBar#sidebarPlanBar::chunk {{
    background: {t["accent"]};
    border-radius: 2px;
}}

/* Project selector card */
QFrame#projectSelector {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QFrame#projectSelector:hover {{
    background: {t["surface_alt"]};
}}
QLabel#projectSelectorIcon {{
    color: {t["accent_soft"]};
    font-size: 12pt;
}}
QLabel#projectSelectorName {{
    color: {t["text"]};
    font-size: 10pt;
    font-weight: 600;
}}
QLabel#projectSelectorPath {{
    color: {t["text_faint"]};
    font-size: 8pt;
    font-family: {MONO_STACK};
}}

/* Explorer / Source Control / Search section headers */
QWidget#explorerSectionHeaderRow {{
    background: {t["sidebar"]};
}}
QToolButton#explorerSectionHeader {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {r_sm}px;
    padding: 1px 6px;
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}
QToolButton#explorerSectionHeader:hover {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
}}
QLabel#explorerBadge {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
    border: 1px solid {accent_25};
    border-radius: {r_pill}px;
    padding: 0px 6px;
    font-size: 7.5pt;
    font-weight: 700;
    font-family: {MONO_STACK};
    min-width: 16px;
    min-height: 14px;
    max-height: 14px;
    qproperty-alignment: AlignCenter;
}}

/* Explorer action bar + tree */
QWidget#explorerActionBar {{
    background: {t["sidebar"]};
}}
QToolButton#explorerActionButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 2px 6px;
    font-size: 9.5pt;
}}
QToolButton#explorerActionButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["border"]};
}}
QTreeView#explorerTree {{
    background: {t["bg"]};
    border: none;
    outline: none;
    padding: 2px 2px;
}}
QTreeView#explorerTree::item {{
    padding: 1px 6px;
    border-radius: {r_sm}px;
    margin: 0px 2px;
}}
QTreeView#explorerTree::item:hover {{
    background: {t["surface_alt"]};
}}
QTreeView#explorerTree::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
}}
QTreeView#explorerTree::branch {{
    background: transparent;
    color: {t["text_muted"]};
}}
/* Dense rows for the flat lists that live inside sidebar sections
   (search results, git changes, diagnostics). */
QTreeWidget#flatTree, QTreeView#flatTree {{
    padding: 2px 2px;
}}
QTreeWidget#flatTree::item, QTreeView#flatTree::item {{
    padding: 3px 8px;
    border-radius: {r_sm}px;
    margin: 0px 2px;
}}
QTreeWidget#flatTree::item:hover, QTreeView#flatTree::item:hover {{
    background: {t["surface_alt"]};
}}
QTreeWidget#flatTree::item:selected, QTreeView#flatTree::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
}}

/* Empty state in explorer */
QFrame#explorerEmpty {{
    background: {t["sidebar"]};
}}
QLabel#explorerEmptyTitle {{
    color: {t["text"]};
    font-size: 11.5pt;
    font-weight: 700;
}}
QLabel#explorerEmptyHint {{
    color: {t["text_muted"]};
    font-size: 9.5pt;
}}
QPushButton#explorerEmptyButton[primary="true"] {{
    background: {t["accent_soft"]};
    color: {primary_fg};
    border: 1px solid {t["accent_border"]};
    border-top-color: {_rgba("#ffffff", 0.28)};
    border-radius: {r_sm}px;
    padding: 7px 14px;
    font-size: 10pt;
    font-weight: 600;
}}
QPushButton#explorerEmptyButton[primary="true"]:hover {{
    background: {t["accent_soft"]};
}}
QPushButton#explorerEmptyButton[secondary="true"] {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
}}
QPushButton#explorerEmptyButton[secondary="true"]:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["border_strong"]};
}}

/* ======================================================
   Git panel — Kilo SCM
   ====================================================== */
QWidget#gitBranchRow {{
    background: {t["sidebar"]};
}}
QLabel#gitBranchGlyph {{
    color: {t["accent_soft"]};
    font-size: 10pt;
    font-weight: 600;
}}
QComboBox#flatCombo {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 2px 8px;
    min-height: 18px;
    font-size: 9pt;
    font-weight: 500;
}}
QComboBox#flatCombo:hover {{
    border-color: {t["border_strong"]};
}}
QComboBox#flatCombo:focus {{
    border-color: {t["accent"]};
}}
QWidget#gitCommitBox {{
    background: {t["sidebar"]};
}}
QLineEdit#gitCommitInput {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 4px 8px;
    font-size: 9pt;
}}
QLineEdit#gitCommitInput:hover {{
    border-color: {t["border_strong"]};
}}
QLineEdit#gitCommitInput:focus {{
    border-color: {t["accent"]};
    background: {t["surface"]};
}}
QWidget#gitBranchToolsRow {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QLineEdit#gitNewBranchInput {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 3px 8px;
    font-size: 9pt;
}}
QWidget#gitHistoryHeader {{
    background: {t["sidebar"]};
}}
QLineEdit#gitNewBranchInput:hover {{
    border-color: {t["border_strong"]};
}}
QLineEdit#gitNewBranchInput:focus {{
    border-color: {t["accent"]};
}}
QLabel#gitStatusLine {{
    color: {t["text_muted"]};
    font-size: 8.5pt;
    padding: 0 2px;
    font-family: {MONO_STACK};
}}
QPlainTextEdit#gitDiffView {{
    background: {t["editor_bg"]};
    color: {t["text"]};
    border: 1px solid {t["border_subtle"]};
    border-radius: {r_md}px;
    padding: 8px;
    font-family: {MONO_STACK};
    font-size: 9pt;
}}

/* ======================================================
   Web-parity chrome: logo, dock rail, history page, status
   ====================================================== */
QToolButton#railLogo {{
    background: {t["accent"]};
    color: {primary_fg};
    border: none;
    border-radius: {r_sm}px;
    font-weight: 700;
    font-size: 12pt;
}}
QToolButton#railLogo:hover {{
    background: {t["accent_soft"]};
}}
QToolButton#railBrand {{
    background: transparent;
    border: none;
    border-radius: {r_sm}px;
    padding: 0px;
}}
QLabel#menuBrand {{
    background: transparent;
    border: none;
    padding: 0px;
    margin-left: 4px;
    margin-right: 0px;
}}
QToolButton#railBrand:hover {{
    background: {t["surface_alt"]};
}}
QWidget#railSpacer {{
    background: transparent;
}}
QLabel#historyTitle {{
    color: {t["text"]};
    font-size: 13pt;
    font-weight: 700;
}}
QLabel#historySubtitle {{
    color: {t["text_muted"]};
    font-size: 9pt;
}}
QLineEdit#historySearch {{
    max-width: 420px;
}}
QToolButton#historyFilterButton {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 4px 12px;
    font-size: 9pt;
    font-weight: 500;
}}
QToolButton#historyFilterButton:hover {{
    color: {t["text"]};
}}
QToolButton#historyFilterButton:checked {{
    background: {t["surface"]};
    color: {t["text"]};
    border-color: {border_strong};
    font-weight: 600;
}}
QListWidget#historyList {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {r_lg}px;
    padding: 4px;
    outline: none;
}}
QListWidget#historyList::item {{
    padding: 7px 10px;
    border-radius: {r_sm}px;
    margin: 1px 0;
}}
QPushButton#historyToolButton {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 6px 12px;
    font-size: 9pt;
    font-weight: 500;
}}
QPushButton#historyToolButton:hover {{
    background: {t["surface_alt"]};
    border-color: {border_strong};
}}
QLabel#branchIndicator,
QLabel#privacyIndicator {{
    color: {t["text_muted"]};
    padding: 0 10px;
    font-family: {MONO_STACK};
    font-size: 8pt;
}}
QLabel#branchIndicator:hover,
QLabel#privacyIndicator:hover {{
    color: {t["text"]};
    background: {t["surface_alt"]};
}}
QLabel#statusIcon {{
    padding: 0 2px;
}}
QWidget#modelsPagePanel {{
    background: {t["bg"]};
}}

/* ======================================================
   Docked panels: flat Cursor-style title bars
   ====================================================== */
QDockWidget#dock_terminal,
QDockWidget#dock_explorer,
QDockWidget#dock_agent {{
    border: none;
    background: {t["sidebar"]};
}}
QDockWidget#dock_terminal {{
    border-top: 1px solid {t["border"]};
}}
QDockWidget#dock_explorer {{
    border-right: 1px solid {t["border"]};
}}
QDockWidget#dock_agent {{
    border-left: 1px solid {t["border"]};
}}
QWidget#dockTitleBar {{
    background: {t["sidebar"]};
    border: none;
    min-height: 26px;
}}
QLabel#dockTitleLabel {{
    color: {t["text_muted"]};
    font-size: 8pt;
    font-weight: 500;
    letter-spacing: 0.3px;
    text-transform: uppercase;
}}
QToolButton#dockTitleButton {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {r_sm}px;
    font-size: 8pt;
    min-width: 22px;
    min-height: 22px;
    padding: 2px 7px;
}}
QToolButton#dockTitleButton:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QToolButton#dockTitleButton:focus {{
    border: 1px solid {t["accent_border"]};
}}
QToolButton#splitOpenButton,
QToolButton#splitCloseButton {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {r_sm}px;
    font-size: 8pt;
    padding: 1px 4px;
}}
QToolButton#splitOpenButton:hover,
QToolButton#splitCloseButton:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
/* Bottom panel tabs */
QTabWidget#kali-bottom-tabs {{
    background: transparent;
    border: none;
}}
QTabWidget#kali-bottom-tabs::pane {{
    border: none;
    background: {t["surface"]};
}}
QTabWidget#kali-bottom-tabs QTabBar::tab {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-bottom: 2px solid transparent;
    min-width: 70px;
    padding: 4px 10px;
    margin-right: 2px;
    font-size: 8pt;
}}
QTabWidget#kali-bottom-tabs QTabBar::tab:selected {{
    color: {t["text"]};
    border-bottom: 2px solid {t["accent"]};
}}
QTabWidget#kali-bottom-tabs QTabBar::tab:hover:!selected {{
    color: {t["text"]};
}}
QWidget#panelTabCorner {{
    background: transparent;
}}
QTabWidget#kali-bottom-tabs QTabBar::tab {{
    padding: 5px 12px;
    font-size: 8.5pt;
}}

QWidget#welcomeOverlay {{
    background: {t["editor_bg"]};
}}
QLabel#welcomeLogo {{
    color: {t["accent"]};
    font-size: 30pt;
    font-weight: 700;
}}
QLabel#welcomeTitle {{
    color: {t["text"]};
    font-size: 15pt;
    font-weight: 600;
    padding-top: 6px;
}}
QLabel#welcomeItem {{
    color: {t["text_muted"]};
    font-size: 10pt;
    padding-top: 12px;
}}
/* ======================================================
   Sidebar (Explorer) — Cursor-flat override
   Flat surfaces, no cards, compact rows, text-only chrome
   ====================================================== */
QWidget#explorerPanel {{
    background: {t["sidebar"]};
    border: none;
}}
/* Workspace header: flat strip, no card box */
QFrame#projectSelector {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {t["border_subtle"]};
    border-radius: 0;
    padding: 2px 0;
}}
QFrame#projectSelector:hover {{
    background: {t["surface_alt"]};
}}
QFrame#projectSelector:focus {{
    background: {t["surface_alt"]};
    border: 1px solid {t["accent_border"]};
}}
QLabel#projectSelectorIcon {{
    background: transparent;
    border: none;
}}
QLabel#projectSelectorName {{
    color: {t["text"]};
    font-size: 9pt;
    font-weight: 600;
    background: transparent;
}}
QLabel#projectSelectorPath {{
    color: {t["text_faint"]};
    font-size: 7.5pt;
    background: transparent;
}}
/* View switcher: transparent strip under the header */
QWidget#explorerTabRow {{
    background: transparent;
    border: none;
}}
QToolButton#explorerTabButton {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {r_sm}px;
    padding: 4px;
}}
QToolButton#explorerTabButton:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QToolButton#explorerTabButton:checked {{
    background: {t["surface_hover"]};
    color: {t["accent_soft"]};
}}
/* Action bar + buttons: quiet, hover-only */
QWidget#explorerActionBar {{
    background: transparent;
    border: none;
}}
QToolButton#explorerActionButton {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {r_sm}px;
    padding: 2px;
}}
QToolButton#explorerActionButton:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
/* Filter box: invisible chrome until focus */
QWidget#explorerFilterBar {{
    background: transparent;
    border: none;
}}
QLineEdit#searchBar {{
    background: transparent;
    color: {t["text"]};
    border: 1px solid transparent;
    border-bottom: 1px solid {t["border"]};
    border-radius: 0;
    padding: 3px 6px;
    font-size: 8.5pt;
}}
QLineEdit#searchBar:focus {{
    border-bottom: 1px solid {t["accent"]};
    background: {t["surface_recessed"]};
}}
/* File tree: full-bleed rows on the sidebar surface */
QTreeView#explorerTree {{
    background: {t["sidebar"]};
    border: none;
    outline: none;
    padding-top: 2px;
}}
QTreeView#explorerTree::item {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-radius: {r_sm}px;
    margin: 0 6px;
    padding: 2px 4px;
}}
QTreeView#explorerTree::item:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QTreeView#explorerTree::item:selected {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QTreeView#explorerTree::branch {{
    background: transparent;
    border: none;
}}
/* Empty state: flat, no boxed card */
QFrame#explorerEmpty {{
    background: transparent;
    border: none;
}}
QWidget#inlinePromptBar {{
    background: {t["surface"]};
    border: 1px solid {t["border_strong"]};
    border-radius: {r_md}px;
}}
QLabel#inlinePromptKey {{
    color: {t["accent_soft"]};
    font-size: 8pt;
    font-weight: 600;
}}
QLineEdit#inlinePromptInput {{
    background: transparent;
    border: none;
    color: {t["text"]};
    font-size: 10pt;
}}
QWidget#inlineDiffPreview {{
    background: {t["surface"]};
    border: 1px solid {t["border_strong"]};
    border-radius: {r_md}px;
}}
QLabel#inlineDiffTitle {{
    color: {t["text"]};
    font-size: 9pt;
    font-weight: 600;
}}
QPlainTextEdit#inlineDiffView {{
    background: {t["editor_bg"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    color: {t["text"]};
}}
QPushButton#inlineAcceptButton {{
    background: {t["accent"]};
    color: #ffffff;
    border: none;
    border-radius: {r_sm}px;
    padding: 4px 14px;
    font-weight: 600;
}}
QPushButton#inlineAcceptButton:hover {{
    background: {t["accent_strong"]};
}}
QPushButton#inlineRejectButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 4px 14px;
}}
QPushButton#inlineRejectButton:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
/* ======================================================
   VS Code parity chrome: command center, Open Editors,
   Problems table and status-bar language indicators
   ====================================================== */
QToolButton#commandCenter {{
    background: {t["surface"]};
    color: {t["text_faint"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 1px 12px;
    font-size: 8.5pt;
    text-align: center;
}}
QToolButton#commandCenter:hover {{
    background: {t["surface_alt"]};
    border-color: {t["border_strong"]};
    color: {t["text_muted"]};
}}
QWidget#openEditorsSection {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border_subtle"]};
}}
QToolButton#openEditorsHeader {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    padding: 3px 2px;
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.4px;
}}
QToolButton#openEditorsHeader:hover {{
    color: {t["text"]};
}}
QLabel#openEditorsCount {{
    color: {t["text_faint"]};
    font-size: 8pt;
    padding: 0 4px;
}}
QListWidget#openEditorsList {{
    background: transparent;
    border: none;
    outline: none;
    padding: 0 2px 4px 2px;
    max-height: 168px;
}}
QListWidget#openEditorsList::item {{
    background: transparent;
    border: none;
    padding: 0;
}}
QListWidget#openEditorsList::item:selected {{
    background: {t["surface_alt"]};
    border-radius: {r_xs}px;
}}
QWidget#openEditorRow {{
    background: transparent;
}}
QWidget#openEditorRow[active="true"] {{
    background: {t["surface_alt"]};
    border-radius: {r_xs}px;
}}
QLabel#openEditorName {{
    color: {t["text_muted"]};
    font-size: 9pt;
}}
QWidget#openEditorRow[active="true"] QLabel#openEditorName {{
    color: {t["text"]};
}}
QLabel#openEditorDirty {{
    color: {t["text_muted"]};
    font-size: 9pt;
}}
QToolButton#openEditorClose {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {r_xs}px;
    font-size: 7pt;
    padding: 0;
}}
QToolButton#openEditorClose:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QTableWidget#problemsTable {{
    background: {t["surface"]};
    color: {t["text"]};
    border: none;
    gridline-color: {t["border_subtle"]};
    selection-background-color: {t["surface_alt"]};
    selection-color: {t["text"]};
    font-size: 9pt;
}}
QTableWidget#problemsTable QHeaderView::section {{
    background: {t["surface"]};
    color: {t["text_muted"]};
    border: none;
    border-bottom: 1px solid {t["border_subtle"]};
    padding: 3px 8px;
    font-size: 8pt;
    font-weight: 600;
}}
QStatusBar QLabel#problemsIndicator,
QStatusBar QLabel#indentIndicator,
QStatusBar QLabel#encodingIndicator,
QStatusBar QLabel#eolIndicator {{
    color: {t["text_muted"]};
    padding: 0 8px;
    font-family: {MONO_STACK};
    font-size: 7.5pt;
}}
QStatusBar QLabel#problemsIndicator:hover,
QStatusBar QLabel#indentIndicator:hover {{
    color: {t["text"]};
    background: {t["surface_alt"]};
}}
/* ======================================================
   Outline view + notifications (toasts and status entry)
   ====================================================== */
QWidget#outlineSection {{
    background: {t["sidebar"]};
    border-top: 1px solid {t["border_subtle"]};
}}
QToolButton#outlineHeader {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    padding: 3px 2px;
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.4px;
}}
QToolButton#outlineHeader:hover {{
    color: {t["text"]};
}}
QLabel#outlineCount {{
    color: {t["text_faint"]};
    font-size: 8pt;
    padding: 0 4px;
}}
QListWidget#outlineList {{
    background: transparent;
    border: none;
    outline: none;
    padding: 0 2px 4px 2px;
    max-height: 168px;
}}
QListWidget#outlineList::item {{
    padding: 3px 6px;
    border-radius: {r_xs}px;
    color: {t["text_muted"]};
    font-size: 9pt;
}}
QListWidget#outlineList::item:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QListWidget#outlineList::item:selected {{
    background: {accent_subtle};
    color: {t["text"]};
}}
QWidget#timelineSection {{
    background: {t["sidebar"]};
    border-top: 1px solid {t["border_subtle"]};
}}
QToolButton#timelineHeader {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    padding: 4px 2px;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.6px;
}}
QToolButton#timelineHeader:hover {{
    color: {t["text"]};
}}
QLabel#timelineCount {{
    color: {t["text_faint"]};
    font-size: 7.5pt;
}}
QListWidget#timelineList {{
    background: transparent;
    border: none;
    outline: none;
    padding: 0 2px 4px 2px;
    max-height: 168px;
}}
QListWidget#timelineList::item {{
    padding: 3px 6px;
    border-radius: {r_xs}px;
    color: {t["text_muted"]};
    font-size: 9pt;
}}
QListWidget#timelineList::item:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QListWidget#timelineList::item:selected {{
    background: {accent_subtle};
    color: {t["text"]};
}}
QToolButton#notificationButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-radius: {r_sm}px;
    padding: 0 8px;
    font-family: {MONO_STACK};
    font-size: 7.5pt;
}}
QToolButton#notificationButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QWidget#notificationToast {{
    background: {t["surface"]};
    border: 1px solid {t["border_strong"]};
    border-radius: {r_md}px;
}}
QWidget#notificationToast[kind="success"] {{
    border-color: {t["success"]};
}}
QWidget#notificationToast[kind="warning"] {{
    border-color: {t["warning"]};
}}
QWidget#notificationToast[kind="error"] {{
    border-color: {t["error"]};
}}
QLabel#toastTitle {{
    color: {t["text"]};
    font-size: 9pt;
    font-weight: 600;
}}
QLabel#toastBody {{
    color: {t["text_muted"]};
    font-size: 8.5pt;
}}
QToolButton#toastClose {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {r_xs}px;
    font-size: 7pt;
    padding: 0;
}}
QToolButton#toastClose:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QWidget#toastStack {{
    background: transparent;
}}
/* ======================================================
   Sidebar Explorer — VS Code redesign
   ====================================================== */
QWidget#explorerPanel {{
    background: {t["sidebar"]};
}}
QFrame#projectSelector {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {t["border_subtle"]};
    border-radius: 0;
    padding: 0;
}}
QFrame#projectSelector:hover {{
    background: {t["surface_alt"]};
}}
QFrame#projectSelector:focus {{
    border: 1px solid {t["accent"]};
}}
QLabel#projectSelectorIcon {{
    background: transparent;
    border: none;
}}
QLabel#projectSelectorName {{
    color: {t["text"]};
    font-size: 8.5pt;
    font-weight: 700;
    letter-spacing: 0.8px;
    background: transparent;
}}
QLabel#projectSelectorPath {{
    color: {t["text_faint"]};
    font-size: 7.5pt;
    background: transparent;
}}
QFrame#explorerActionBar {{
    background: {t["sidebar"]};
    border: none;
}}
QToolButton#explorerActionButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-radius: {r_xs}px;
    padding: 0;
}}
QToolButton#explorerActionButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QWidget#explorerFilterBar {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border_subtle"]};
}}
QLineEdit#explorerFilterInput {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border_subtle"]};
    border-radius: {r_sm}px;
    padding: 2px 8px;
    min-height: 20px;
    max-height: 22px;
    font-size: 8.5pt;
}}
QLineEdit#explorerFilterInput:hover {{
    border-color: {t["border_strong"]};
}}
QLineEdit#explorerFilterInput:focus {{
    border-color: {t["accent"]};
}}
QTreeView#explorerTree {{
    background: {t["sidebar"]};
    color: {t["text"]};
    border: none;
    outline: none;
    font-size: 9pt;
}}
QTreeView#explorerTree::item {{
    color: {t["text_muted"]};
    border: none;
    padding: 0 2px;
}}
QTreeView#explorerTree::item:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QTreeView#explorerTree::item:selected {{
    background: {accent_subtle};
    color: {t["text"]};
}}
QTreeView#explorerTree::item:selected:!active {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QTreeView#explorerTree::branch {{
    background: transparent;
    border: none;
    width: 18px;
}}
QTreeView#explorerTree::branch:closed:has-children {{
    image: url({icons_dir}/chevron_right.svg);
}}
QTreeView#explorerTree::branch:open:has-children {{
    image: url({icons_dir}/chevron_down.svg);
}}
QTreeView#explorerTree::branch:hover {{
    background: {t["surface_alt"]};
    border-radius: {r_xs}px;
}}
QToolButton#openEditorsHeader, QToolButton#outlineHeader {{
    color: {t["text_muted"]};
    padding: 4px 2px;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.6px;
}}
QToolButton#openEditorsHeader:hover, QToolButton#outlineHeader:hover {{
    color: {t["text"]};
}}
QLabel#openEditorsCount, QLabel#outlineCount {{
    color: {t["text_faint"]};
    font-size: 7.5pt;
}}
/* ======================================================
   Integrated terminal — VS Code redesign
   ====================================================== */
QTabWidget#terminalTabs {{
    background: {t["terminal_bg"]};
    border: none;
}}
QTabWidget#terminalTabs::pane {{
    border: none;
    background: {t["terminal_bg"]};
}}
QTabWidget#terminalTabs QTabBar {{
    background: {t["surface"]};
    qproperty-drawBase: 0;
}}
QTabWidget#terminalTabs QTabBar::tab {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-top: 2px solid transparent;
    padding: 4px 14px 4px 10px;
    margin: 0;
    font-size: 8.5pt;
}}
QTabWidget#terminalTabs QTabBar::tab:selected {{
    color: {t["text"]};
    background: {t["terminal_bg"]};
    border-top: 2px solid {t["accent"]};
}}
QTabWidget#terminalTabs QTabBar::tab:hover:!selected {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QWidget#terminalTabCorner {{
    background: {t["surface"]};
}}
QToolButton#terminalToolButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-radius: {r_xs}px;
    padding: 0;
}}
QToolButton#terminalToolButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QPlainTextEdit#terminalOutput {{
    background: {t["terminal_bg"]};
    color: {t["terminal_fg"]};
    padding: 8px 12px;
    font-family: {MONO_STACK};
    font-size: 10pt;
}}
QWidget#terminalInputRow {{
    background: {t["terminal_bg"]};
    border-top: 1px solid {t["border_subtle"]};
}}
QLineEdit#terminalInput {{
    background: transparent;
    border: none;
    color: {t["terminal_fg"]};
    padding: 2px 4px;
    selection-background-color: {t["selection"]};
}}
QLabel#terminalPrompt {{
    color: {t["accent"]};
    font-family: {MONO_STACK};
    font-weight: 700;
    font-size: 10pt;
    padding: 0 2px;
}}
QLabel#terminalCwd {{
    color: {t["text_faint"]};
    font-size: 8.5pt;
    font-family: {MONO_STACK};
    padding: 0 2px;
}}
QToolButton#terminalHistoryButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 2px 4px;
}}
QToolButton#terminalHistoryButton:hover {{
    background: {t["surface_alt"]};
    border-color: {t["border"]};
}}
QToolButton#terminalHistoryButton::menu-indicator {{
    image: none;
    width: 0;
}}
/* ======================================================
   Settings workspace — VS Code redesign
   ====================================================== */
QLabel#settingsTitle {{
    color: {t["text"]};
    font-size: 13pt;
    font-weight: 600;
}}
QLineEdit#settingsSearch {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 5px 10px;
    min-height: 22px;
    font-size: 9.5pt;
}}
QLineEdit#settingsSearch:hover {{
    border-color: {t["border_strong"]};
}}
QLineEdit#settingsSearch:focus {{
    border-color: {t["accent"]};
}}
QToolButton#settingsIconButton {{
    background: {t["surface"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 5px 10px;
    font-family: {MONO_STACK};
    font-size: 9pt;
    font-weight: 600;
}}
QToolButton#settingsIconButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton#settingsIconButton:checked {{
    background: {accent_subtle};
    border-color: {t["accent"]};
    color: {t["text"]};
}}
QLabel#settingLabel {{
    color: {t["text"]};
    font-size: 9.5pt;
    font-weight: 500;
}}
QPlainTextEdit#settingsJsonEditor {{
    background: {t["terminal_bg"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
    padding: 10px 12px;
    font-family: {MONO_STACK};
    font-size: 9.5pt;
    selection-background-color: {t["selection"]};
}}
/* ======================================================
   Command palette / quick open — VS Code redesign
   ====================================================== */
QFrame#paletteSurface {{
    background: {t["surface"]};
    border: 1px solid {t["border_strong"]};
    border-radius: {r_lg}px;
}}
QWidget#paletteInputRow {{
    background: {t["surface"]};
    border-bottom: 1px solid {t["border"]};
}}
QLabel#palettePrefix {{
    color: {t["accent_soft"]};
    font-family: {MONO_STACK};
    font-size: 11pt;
    font-weight: 600;
    padding-right: 2px;
}}
QLineEdit#paletteInput {{
    background: transparent;
    border: none;
    border-radius: 0;
    color: {t["text"]};
    padding: 8px 2px;
    font-size: 10.5pt;
}}
QLineEdit#paletteInput:focus {{
    border: none;
}}
QListWidget#paletteList {{
    background: transparent;
    border: none;
    padding: 4px 6px;
    outline: none;
}}
QListWidget#paletteList::item {{
    padding: 0;
    border-radius: {r_sm}px;
    color: {t["text_muted"]};
}}
QListWidget#paletteList::item:selected {{
    background: {accent_subtle};
    color: {t["text"]};
}}
QListWidget#paletteList::item:hover:!selected {{
    background: {t["surface_alt"]};
}}
QListWidget#paletteList::item:disabled {{
    color: {t["text_faint"]};
    padding: 6px 12px 0;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.6px;
}}
QWidget#paletteRow {{
    background: transparent;
}}
QLabel#paletteLabel {{
    color: {t["text"]};
    font-size: 9.5pt;
}}
QLabel#paletteDetail {{
    color: {t["text_faint"]};
    font-size: 8pt;
}}
QLabel#paletteHint {{
    color: {t["text_faint"]};
    font-size: 8pt;
}}
/* ======================================================
   Editor breadcrumb bar (path + symbol dropdown)
   ====================================================== */
QWidget#breadcrumbBar {{
    background: {t["editor_bg"]};
    border-bottom: 1px solid {t["border_subtle"]};
    min-height: 24px;
    max-height: 24px;
}}
QLabel#breadcrumbSegment {{
    color: {t["text_muted"]};
    font-size: 8.5pt;
    padding: 0 3px;
}}
QLabel#breadcrumbFile {{
    color: {t["text"]};
    font-size: 8.5pt;
    font-weight: 500;
    padding: 0 3px;
}}
QToolButton#breadcrumbSymbol {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-radius: {r_xs}px;
    padding: 1px 6px;
    font-size: 8.5pt;
}}
QToolButton#breadcrumbSymbol:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
/* ======================================================
   Split terminal (second tab group) + divider
   ====================================================== */
QTabWidget#terminalTabsB {{
    background: {t["terminal_bg"]};
    border: none;
}}
QTabWidget#terminalTabsB::pane {{
    border: none;
    background: {t["terminal_bg"]};
}}
QTabWidget#terminalTabsB QTabBar {{
    background: {t["surface"]};
    qproperty-drawBase: 0;
}}
QTabWidget#terminalTabsB QTabBar::tab {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-top: 2px solid transparent;
    padding: 4px 14px 4px 10px;
    margin: 0;
    font-size: 8.5pt;
}}
QTabWidget#terminalTabsB QTabBar::tab:selected {{
    color: {t["text"]};
    background: {t["terminal_bg"]};
    border-top: 2px solid {t["accent"]};
}}
QTabWidget#terminalTabsB QTabBar::tab:hover:!selected {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QSplitter#terminalSplitter::handle {{
    background: {t["border"]};
    width: 1px;
}}
QSplitter#terminalSplitter::handle:hover {{
    background: {t["accent"]};
}}
/* ======================================================
   Search panel — VS Code redesign
   ====================================================== */
QWidget#searchPanelBody,
QWidget#searchPanelHeader {{
    background: {t["sidebar"]};
}}
QWidget#searchPanelBody QLineEdit#searchBar {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 3px 8px;
    min-height: 22px;
    max-height: 24px;
    font-size: 9pt;
}}
QWidget#searchPanelBody QLineEdit#searchBar:hover {{
    border-color: {t["border_strong"]};
}}
QWidget#searchPanelBody QLineEdit#searchBar:focus {{
    border-color: {t["accent"]};
}}
QToolButton#searchOptionButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid transparent;
    border-radius: {r_xs}px;
    padding: 2px 6px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    font-weight: 600;
}}
QToolButton#searchOptionButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton#searchOptionButton:checked {{
    background: {accent_subtle};
    border-color: {t["accent"]};
    color: {t["text"]};
}}
QWidget#searchReplaceBar {{
    background: transparent;
}}
QLabel#searchStatus {{
    color: {t["text_faint"]};
    font-size: 8pt;
    padding: 2px 2px;
}}
QLabel#searchStatus[state="busy"] {{
    color: {t["accent_soft"]};
}}
QLabel#searchStatus[state="fail"] {{
    color: {t["error"]};
}}
QLabel#searchStatus[state="warn"] {{
    color: {t["warning"]};
}}
QTreeWidget#searchResultsTree {{
    background: transparent;
    border: none;
    outline: none;
    color: {t["text_muted"]};
    font-size: 8.5pt;
}}
QTreeWidget#searchResultsTree::item {{
    padding: 2px 2px;
    min-height: 20px;
}}
QTreeWidget#searchResultsTree::item:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QTreeWidget#searchResultsTree::item:selected {{
    background: {accent_subtle};
    color: {t["text"]};
}}
/* ======================================================
   Run and Debug panel
   ====================================================== */
QWidget#runDebugPanel,
QWidget#runDebugToolbar {{
    background: {t["sidebar"]};
}}
QComboBox#runConfigCombo {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 3px 8px;
    min-height: 20px;
    font-size: 8.5pt;
}}
QComboBox#runConfigCombo:hover {{
    border-color: {t["border_strong"]};
}}
QToolButton#debugStartButton,
QToolButton#debugStopButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {r_xs}px;
    padding: 2px;
}}
QToolButton#debugStartButton:hover {{
    background: {t["surface_alt"]};
    border-color: {t["success"]};
}}
QToolButton#debugStopButton:hover {{
    background: {t["surface_alt"]};
    border-color: {t["error"]};
}}
QToolButton#debugStartButton:disabled,
QToolButton#debugStopButton:disabled {{
    color: {t["text_faint"]};
}}
QLabel#debugStatus {{
    color: {t["text_faint"]};
    font-size: 8pt;
    padding: 2px 8px 4px 8px;
}}
QListWidget#breakpointsList,
QListWidget#variablesList,
QListWidget#watchList,
QListWidget#callStackList {{
    background: transparent;
    border: none;
    outline: none;
    color: {t["text_muted"]};
    font-size: 8.5pt;
    padding: 2px 4px;
}}
QListWidget#breakpointsList::item,
QListWidget#variablesList::item,
QListWidget#watchList::item,
QListWidget#callStackList::item {{
    padding: 3px 4px;
    min-height: 18px;
}}
QListWidget#breakpointsList::item:hover,
QListWidget#variablesList::item:hover,
QListWidget#watchList::item:hover,
QListWidget#callStackList::item:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
/* ======================================================
   Agent rail — VS Code-style flat sessions list
   ====================================================== */
QWidget#sessionsSidebar {{
    background: {t["sidebar"]};
    border-right: none;
}}
QLabel#sessionsHeader {{
    color: {t["text_muted"]};
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.8px;
    text-transform: uppercase;
}}
QPushButton#sessionsNewButton {{
    background: transparent;
    color: {t["text"]};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 5px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 500;
}}
QPushButton#sessionsNewButton:hover:!disabled {{
    background: {t["surface_hover"]};
}}
QPushButton#sessionsNewButton:pressed:!disabled {{
    background: {t["surface_alt"]};
}}
QPushButton#sessionsNewButton:focus {{
    border: 1px solid {t["accent_border"]};
}}
QLineEdit#sessionsSearch {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border_subtle"]};
    border-radius: {r_sm}px;
    padding: 2px 8px;
    min-height: 20px;
    max-height: 24px;
    font-size: 8.5pt;
}}
QLineEdit#sessionsSearch:hover {{
    border-color: {t["border_strong"]};
}}
QLineEdit#sessionsSearch:focus {{
    border-color: {t["accent"]};
}}
QWidget#sessionRow {{
    background: transparent;
    border-radius: {r_sm}px;
}}
QWidget#sessionRow[hovered="true"] {{
    background: {t["surface_hover"]};
}}
QWidget#sessionRow[active="true"] {{
    background: {accent_subtle};
}}
QWidget#sessionRow[active="true"] QFrame#sessionAccent {{
    background: {t["accent"]};
}}
QLabel#sessionTitle {{
    color: {t["text"]};
    font-size: 9pt;
    font-weight: 500;
}}
QLabel#sessionMeta {{
    color: {t["text_faint"]};
    font-size: 7.5pt;
}}
QWidget#sessionRow[active="true"] QLabel#sessionTitle {{
    color: {t["text"]};
    font-weight: 600;
}}
/* Plan rail steps */
QWidget#planSidebar {{
    background: {t["sidebar"]};
}}
QFrame#planStepRow {{
    background: transparent;
    border: 1px solid {t["border_subtle"]};
    border-radius: {r_sm}px;
}}
/* ======================================================
   Multi-root workspace folder strip
   ====================================================== */
QWidget#workspaceFolders {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QToolButton#workspaceFolderChip {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    padding: 2px 7px;
    font-size: 8pt;
    font-weight: 600;
}}
QToolButton#workspaceFolderChip:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton#workspaceFolderChip:checked {{
    background: {accent_subtle};
    border-color: {t["accent"]};
    color: {t["text"]};
}}
/* ======================================================
   Extensions view
   ====================================================== */
QWidget#extensionsView,
QWidget#extensionsToolbar,
QWidget#extensionsContainer {{
    background: {t["sidebar"]};
}}
QLineEdit#extensionSearchInput {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 3px 8px;
    min-height: 22px;
    max-height: 24px;
    font-size: 9pt;
}}
QLineEdit#extensionSearchInput:focus {{
    border-color: {t["accent"]};
}}
QToolButton#extensionsRefreshButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {r_xs}px;
}}
QToolButton#extensionsRefreshButton:hover {{
    background: {t["surface_alt"]};
}}
QLabel#extensionsCount {{
    color: {t["text_faint"]};
    font-size: 8pt;
    padding: 0 8px 4px 8px;
}}
QFrame#extensionCard {{
    background: transparent;
    border: none;
    border-radius: {r_sm}px;
}}
QFrame#extensionCard:hover {{
    background: {t["surface_alt"]};
}}
QLabel#extensionName {{
    color: {t["text"]};
    font-size: 8.5pt;
    font-weight: 600;
}}
QLabel#extensionDescription {{
    color: {t["text_muted"]};
    font-size: 8pt;
}}
QLabel#extensionBadge {{
    color: {t["accent_soft"]};
    font-size: 7pt;
    font-weight: 700;
    padding: 1px 4px;
}}
QLabel#extensionBadge[disabled="true"] {{
    color: {t["text_faint"]};
}}
QToolButton#extensionAction {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 2px 7px;
    font-size: 7.5pt;
}}
QToolButton#extensionAction:hover {{
    background: {accent_subtle};
    border-color: {t["accent"]};
    color: {t["text"]};
}}
QLabel#extensionsEmpty {{
    color: {t["text_faint"]};
    font-size: 8.5pt;
    padding: 16px;
}}
/* ======================================================
   Keyboard Shortcuts dialog
   ====================================================== */
QDialog#keybindingsDialog {{
    background: {t["bg"]};
}}
QLineEdit#keybindingsSearch,
QLineEdit#keybindingsCapture {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    padding: 5px 9px;
    min-height: 24px;
}}
QLineEdit#keybindingsSearch:focus,
QLineEdit#keybindingsCapture:focus {{
    border-color: {t["accent"]};
}}
QTreeWidget#keybindingsTree {{
    background: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {r_sm}px;
    font-size: 9pt;
    outline: none;
}}
QTreeWidget#keybindingsTree::item {{
    padding: 5px 6px;
    min-height: 24px;
}}
QTreeWidget#keybindingsTree::item:hover {{
    background: {t["surface_hover"]};
}}
QTreeWidget#keybindingsTree::item:selected {{
    background: {accent_subtle};
    color: {t["text"]};
}}
QTreeWidget#keybindingsTree QHeaderView::section {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: none;
    border-bottom: 1px solid {t["border"]};
    padding: 6px 8px;
    font-size: 8pt;
    font-weight: 600;
}}
QLabel#keybindingsCaptureLabel {{
    color: {t["text_muted"]};
    font-size: 8.5pt;
}}
{cyber_extra}
""" + _clean_lightweight_qss(theme, t) + chat_qss(theme, t) + _status_button_qss(t) + page_shell_qss(t) + (glass_qss(theme, t) if glass else "") + component_qss(t) + (sidebar_qss(theme, t) if glass else "") + (depth_qss(theme, t) if glass else "") + main_section_qss(theme, t) + (compact_qss(t) if density == "compact" else "") + sidebar_suite_qss(theme, t) + review_surface_qss(theme, t) + panel_views_qss(theme, t) + notifications_qss(theme, t) + auxiliary_surfaces_qss(theme, t) + settings_pages_qss(theme, t) + agent_cards_qss(theme, t) + chat_v2_qss(theme, t)
    return apply_type_scale(qss)
