"""KALI design tokens and theme stylesheet builder (flat, Cursor-inspired chrome).

One source of truth for colours, spacing and chrome. Widgets that paint their
own surfaces (editor, terminal, chat, git) read tokens instead of hardcoding
hex values.

Themes: ``dark`` (near-black default palette), ``light``, ``cyber``, ``cursor``
and ``system`` (follows the OS).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

THEMES = ("dark", "light", "cyber", "system", "cursor")

DARK: dict[str, Any] = {
    # Cursor-inspired palette: near-black charcoal surfaces, electric-blue
    # accent, soft 1px borders, minimal elevation (flat, hard-edged).
    "bg": "#0f1115",
    "sidebar": "#13151b",
    "surface": "#181a1f",
    "panel": "#181a1f",
    "surface_alt": "#1f222a",
    "surface_hover": "#242731",
    "surface_raised": "#1c1e25",
    "surface_recessed": "#0c0e12",
    "border": "#2a2d33",
    "border_strong": "#363a41",
    "border_subtle": "#23252c",
    "text": "#e9ebf1",
    "text_muted": "#8b8e96",
    "text_faint": "#5c5f66",
    "accent": "#3b82f6",
    "accent_soft": "#5b9bf7",
    "accent_strong": "#2563eb",
    "accent_border": "#3b82f6",
    "selection": "#2a3a55",
    "success": "#1f8a65",
    "success_soft": "#0e2b22",
    "success_border": "#2a6b52",
    "warning": "#d9a441",
    "warning_soft": "#332a12",
    "warning_border": "#6b5220",
    "error": "#cf2d56",
    "error_soft": "#33121b",
    "error_border": "#7a1e33",
    "editor_bg": "#0f1115",
    "editor_fg": "#e9ebf1",
    "gutter_bg": "#13151b",
    "gutter_fg": "#5c5f66",
    "gutter_current": "#c9ccd4",
    "current_line": "#16181d",
    "terminal_bg": "#0f1115",
    "terminal_fg": "#e9ebf1",
    "card_bg": "#181a1f",
    "grid_color": "#23252c",
    "health_healthy": "#1f8a65",
    "health_unhealthy": "#cf2d56",
    "health_unknown": "#5c5f66",
    "chat_user_bg": "#1e2430",
    "chat_user_border": "#2a3547",
    "chat_assistant_bg": "#181a1f",
    "chat_assistant_border": "#2a2d33",
    "chat_tool_bg": "#15181d",
    "chat_tool_border": "#22252b",
    "chat_composer_bg": "#13151b",
    "scroll_thumb": "#3a3e45",
    "scroll_track": "transparent",
    # Flat elevation: Cursor chrome is nearly flat, subtle bevels only.
    "bevel_top": "rgba(255, 255, 255, 0.03)",
    "bevel_top_strong": "rgba(255, 255, 255, 0.06)",
    "bevel_bottom": "rgba(0, 0, 0, 0.20)",
    "bevel_bottom_strong": "rgba(0, 0, 0, 0.28)",
    "syntax": {
        "Keyword": "#c586c0",
        "Keyword.Type": "#4ec9b0",
        "Keyword.Constant": "#569cd6",
        "Keyword.Namespace": "#c586c0",
        "Name.Builtin": "#4ec9b0",
        "Name.Builtin.Pseudo": "#569cd6",
        "Name.Class": "#4ec9b0",
        "Name.Function": "#dcdcaa",
        "Name.Decorator": "#dcdcaa",
        "Name.Attribute": "#9cdcfe",
        "Name.Tag": "#569cd6",
        "Name.Variable": "#9cdcfe",
        "Name.Constant": "#4fc1ff",
        "String": "#ce9178",
        "Literal.String": "#ce9178",
        "String.Doc": "#6a9e57",
        "String.Escape": "#d7ba7d",
        "Number": "#b5cea8",
        "Literal.Number": "#b5cea8",
        "Comment": "#6a9955",
        "Operator": "#8d9ab0",
        "Punctuation": "#8d9ab0",
    },
}

LIGHT: dict[str, Any] = {
    # Light counterpart ported from the web client (``:root`` light tokens).
    "bg": "#f4f6fb",
    "sidebar": "#fcfdff",
    "surface": "#ffffff",
    "panel": "#ffffff",
    "surface_alt": "#eef2f8",
    "surface_hover": "#e5ebf4",
    "surface_raised": "#ffffff",
    "surface_recessed": "#e5ebf4",
    "border": "#dce2ec",
    "border_strong": "#c4cddb",
    "border_subtle": "#e8edf3",
    "text": "#10141b",
    "text_muted": "#56606e",
    "text_faint": "#7b8494",
    "accent": "#2563eb",
    "accent_soft": "#3478f6",
    "accent_strong": "#1d4ed8",
    "accent_border": "#a5c2f7",
    "selection": "#d6e2fd",
    "success": "#128a4e",
    "success_soft": "#dcfce7",
    "success_border": "#86efac",
    "warning": "#a15c00",
    "warning_soft": "#fef3c7",
    "warning_border": "#fde68a",
    "error": "#c62828",
    "error_soft": "#fee2e2",
    "error_border": "#fca5a5",
    "editor_bg": "#ffffff",
    "editor_fg": "#10141b",
    "gutter_bg": "#f8fafc",
    "gutter_fg": "#94a3b8",
    "gutter_current": "#57606a",
    "current_line": "#eef3fb",
    "terminal_bg": "#ffffff",
    "terminal_fg": "#10141b",
    "card_bg": "#ffffff",
    "grid_color": "#e8edf3",
    "health_healthy": "#128a4e",
    "health_unhealthy": "#c62828",
    "health_unknown": "#7b8494",
    "chat_user_bg": "#eaf1ff",
    "chat_user_border": "#c9d8f5",
    "chat_assistant_bg": "#f8fafc",
    "chat_assistant_border": "#e2e8f0",
    "chat_tool_bg": "#f1f5f9",
    "chat_tool_border": "#e2e8f0",
    "chat_composer_bg": "#ffffff",
    "scroll_thumb": "#cfd6e3",
    "scroll_track": "transparent",
    # Architectural bevel elevation from the web depth system.
    "bevel_top": "rgba(255, 255, 255, 0.90)",
    "bevel_top_strong": "rgba(255, 255, 255, 0.95)",
    "bevel_bottom": "rgba(15, 23, 42, 0.05)",
    "bevel_bottom_strong": "rgba(15, 23, 42, 0.08)",
    "syntax": {
        "Keyword": "#8250df",
        "Keyword.Type": "#0550ae",
        "Keyword.Constant": "#0550ae",
        "Keyword.Namespace": "#8250df",
        "Name.Builtin": "#0550ae",
        "Name.Builtin.Pseudo": "#0550ae",
        "Name.Class": "#0550ae",
        "Name.Function": "#6639ba",
        "Name.Decorator": "#6639ba",
        "Name.Attribute": "#953800",
        "Name.Tag": "#116329",
        "Name.Variable": "#953800",
        "Name.Constant": "#0550ae",
        "String": "#0a3069",
        "Literal.String": "#0a3069",
        "String.Doc": "#116329",
        "String.Escape": "#953800",
        "Number": "#0550ae",
        "Literal.Number": "#0550ae",
        "Comment": "#6e7781",
        "Operator": "#57606a",
        "Punctuation": "#57606a",
    },
}

CYBER: dict[str, Any] = {
    "bg": "#05070a",
    "sidebar": "#080c14",
    "surface": "#0a0e18",
    "panel": "#0c111a",
    "surface_alt": "#111926",
    "surface_hover": "#1a2336",
    "surface_raised": "#111926",
    "surface_recessed": "#080c12",
    "border": "#1e2838",
    "border_strong": "#2a3548",
    "border_subtle": "#182030",
    "text": "#e8ecf4",
    "text_muted": "#8b99ab",
    "text_faint": "#4f5e72",
    "accent": "#00f0ff",
    "accent_soft": "#40f4ff",
    "accent_strong": "#00b8cc",
    "accent_border": "#00a8b4",
    "selection": "#0d2a3d",
    "success": "#00ff9d",
    "success_soft": "#003d26",
    "success_border": "#008f5e",
    "warning": "#ffb800",
    "warning_soft": "#3d2f00",
    "warning_border": "#7a5a00",
    "error": "#ff3366",
    "error_soft": "#3d0814",
    "error_border": "#7f0d1f",
    "editor_bg": "#060910",
    "editor_fg": "#e8ecf4",
    "gutter_bg": "#080c14",
    "gutter_fg": "#3a4656",
    "gutter_current": "#7a8ba3",
    "current_line": "#0e1520",
    "terminal_bg": "#030508",
    "terminal_fg": "#e8ecf4",
    "card_bg": "#0c111a",
    "grid_color": "#1a2336",
    "health_healthy": "#00ff9d",
    "health_unhealthy": "#ff3366",
    "health_unknown": "#8b99ab",
    "neon_primary": "#00f0ff",
    "neon_secondary": "#7b2fff",
    "neon_tertiary": "#ff3366",
    "chat_user_bg": "#0d1a24",
    "chat_user_border": "#114355",
    "chat_assistant_bg": "#0c111a",
    "chat_assistant_border": "#1e2838",
    "chat_tool_bg": "#080d14",
    "chat_tool_border": "#182233",
    "chat_composer_bg": "#0a0f18",
    "scroll_thumb": "#2a3548",
    "scroll_track": "transparent",
    # 3D bevel elevation tokens for tactile UI
    "bevel_top": "rgba(0, 240, 255, 0.12)",
    "bevel_top_strong": "rgba(0, 240, 255, 0.20)",
    "bevel_bottom": "rgba(0, 0, 0, 0.20)",
    "bevel_bottom_strong": "rgba(0, 0, 0, 0.32)",
    "syntax": {
        "Keyword": "#ff3366",
        "Keyword.Type": "#00f0ff",
        "Keyword.Constant": "#ffb800",
        "Keyword.Namespace": "#7b2fff",
        "Name.Builtin": "#00f0ff",
        "Name.Builtin.Pseudo": "#ffb800",
        "Name.Class": "#7b2fff",
        "Name.Function": "#00ff9d",
        "Name.Decorator": "#ffb800",
        "Name.Attribute": "#40f4ff",
        "Name.Tag": "#ff3366",
        "Name.Variable": "#40f4ff",
        "Name.Constant": "#ffb800",
        "String": "#00ff9d",
        "Literal.String": "#00ff9d",
        "String.Doc": "#8b99ab",
        "String.Escape": "#ffb800",
        "Number": "#ffb800",
        "Literal.Number": "#ffb800",
        "Comment": "#4f5e72",
        "Operator": "#e8ecf4",
        "Punctuation": "#8b99ab",
    },
}

# Cursor IDE palette: near-black ground, off-white type, one electric-blue
# accent reserved for AI/interactive emphasis, Cursor green/rose semantics.
# Flat surfaces with hard edges and minimal elevation.
CURSOR: dict[str, Any] = {
    **DARK,
    "bg": "#0e1014",
    "sidebar": "#121418",
    "surface": "#17191e",
    "panel": "#17191e",
    "surface_alt": "#1e2126",
    "surface_hover": "#22252b",
    "surface_raised": "#1b1d22",
    "surface_recessed": "#0b0d10",
    "border": "#26292f",
    "border_strong": "#32353b",
    "border_subtle": "#1f2126",
    "text": "#ececec",
    "text_muted": "#8b8e96",
    "text_faint": "#5c5f66",
    "accent": "#3b82f6",
    "accent_soft": "#5b9bf7",
    "accent_strong": "#2563eb",
    "accent_border": "#3b82f6",
    "selection": "#2a3a55",
    "success": "#1f8a65",
    "success_soft": "#0e2b22",
    "success_border": "#2a6b52",
    "warning": "#d9a441",
    "warning_soft": "#332a12",
    "warning_border": "#6b5220",
    "error": "#cf2d56",
    "error_soft": "#33121b",
    "error_border": "#7a1e33",
    "editor_bg": "#0e1014",
    "editor_fg": "#ececec",
    "gutter_bg": "#121418",
    "gutter_fg": "#5c5f66",
    "gutter_current": "#c9ccd4",
    "current_line": "#15171c",
    "terminal_bg": "#0e1014",
    "terminal_fg": "#ececec",
    "card_bg": "#17191e",
    "grid_color": "#1f2126",
    "health_healthy": "#1f8a65",
    "health_unhealthy": "#cf2d56",
    "health_unknown": "#5c5f66",
    "chat_user_bg": "#1d232e",
    "chat_user_border": "#29303c",
    "chat_assistant_bg": "#17191e",
    "chat_assistant_border": "#26292f",
    "chat_tool_bg": "#14171c",
    "chat_tool_border": "#212429",
    "chat_composer_bg": "#121418",
    "scroll_thumb": "#36393f",
    "scroll_track": "transparent",
    # Flat surfaces: hard-edged Cursor style, minimal bevel.
    "bevel_top": "rgba(255, 255, 255, 0.02)",
    "bevel_top_strong": "rgba(255, 255, 255, 0.04)",
    "bevel_bottom": "rgba(0, 0, 0, 0.20)",
    "bevel_bottom_strong": "rgba(0, 0, 0, 0.28)",
}

PALETTES = {"dark": DARK, "light": LIGHT, "cyber": CYBER, "cursor": CURSOR}

# -- token scales -------------------------------------------------------
SPACE: dict[str, int] = {"xxs": 2, "xs": 3, "sm": 5, "md": 8, "lg": 12, "xl": 16, "xxl": 24}
RADIUS: dict[str, int] = {"xs": 3, "sm": 5, "md": 6, "lg": 8, "xl": 10, "pill": 9999}
MOTION_MS: dict[str, int] = {"fast": 80, "normal": 140, "slow": 220}
Z: dict[str, int] = {"base": 0, "panel": 10, "sticky": 20, "overlay": 100, "dialog": 200, "toast": 300}
PANEL = {
    "rail": 48,
    "sidebar": 280,
    "agent": 440,
    "timeline": 320,
    "preview": 360,
    "explorer": 240,
    "toolbar": 48,
    "statusbar": 26,
    "rail_button": 40,
}
LAYOUT = {"min_window_width": 1280, "min_window_height": 760}
BREAKPOINTS = {"compact": 680, "tablet": 900, "laptop": 1280, "desktop": 1600}
FONT_STACK = '"Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", system-ui, -apple-system, sans-serif'
MONO_STACK = '"JetBrains Mono", "Cascadia Code", "Fira Code", "Consolas", monospace'


def load_fonts() -> int:
    """Register bundled web fonts (Plus Jakarta Sans, JetBrains Mono).

    Mirrors the web client's typography (``index.css`` font stacks). Safe to
    call more than once and harmless when the asset files are missing.
    """
    fonts_dir = Path(__file__).resolve().parent.parent / "assets" / "fonts"
    if not fonts_dir.is_dir():
        return 0
    try:
        from aura.ui.qt import QFontDatabase
    except Exception:
        return 0
    loaded = 0
    for path in sorted(fonts_dir.glob("*.ttf")):
        try:
            if QFontDatabase.addApplicationFont(str(path)) >= 0:
                loaded += 1
        except Exception:
            continue
    return loaded
TYPE_SCALE: dict[str, dict[str, int | str]] = {
    "display": {"size": 17, "weight": 700},
    "title": {"size": 13, "weight": 600},
    "heading": {"size": 11, "weight": 600},
    "body": {"size": 13, "weight": 400},
    "label": {"size": 11, "weight": 500},
    "caption": {"size": 10, "weight": 400},
    "xs": {"size": 9, "weight": 400},
}
SHADOW = {
    "none": "none",
    "xs": "0 1px 2px rgba(0, 0, 0, 0.25)",
    "sm": "0 2px 4px rgba(0, 0, 0, 0.3), 0 8px 16px rgba(0, 0, 0, 0.2)",
    "md": "0 4px 12px rgba(0, 0, 0, 0.35), 0 16px 32px rgba(0, 0, 0, 0.25)",
    "lg": "0 8px 24px rgba(0, 0, 0, 0.4), 0 32px 64px rgba(0, 0, 0, 0.3)",
    "glow": "0 4px 16px rgba(76, 141, 255, 0.25)",
    "glow_strong": "0 8px 32px rgba(76, 141, 255, 0.35)",
}


def _rgba(hex_color: str, alpha: float) -> str:
    """Convert a #RRGGBB hex string into a Qt-compatible rgba() string."""
    clean = hex_color.lstrip("#")
    if len(clean) != 6:
        return hex_color
    r = int(clean[0:2], 16)
    g = int(clean[2:4], 16)
    b = int(clean[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def theme_contract() -> dict[str, Any]:
    """Key design values other modules and tests can rely on."""
    return {
        "themes": THEMES,
        "space": SPACE,
        "radius": RADIUS,
        "motion": MOTION_MS,
        "z": Z,
        "panel": PANEL,
        "layout": LAYOUT,
        "breakpoints": BREAKPOINTS,
        "typography": TYPE_SCALE,
        "fonts": {"ui": FONT_STACK, "mono": MONO_STACK},
    }


def resolve_theme(theme: str) -> str:
    """Map a stored theme preference to a concrete palette name."""
    if theme == "light":
        return "light"
    if theme == "cyber":
        return "cyber"
    if theme == "cursor":
        return "cursor"
    if theme != "system":
        return "dark"
    # Follow the OS by reading the current Qt palette. Import Qt lazily so this
    # module stays importable without a display (tests, CLI helpers).
    try:
        from aura.ui.qt import QApplication

        app = QApplication.instance()
        if app is not None:
            window = app.palette().window().color()
            return "light" if window.lightness() > 128 else "dark"
    except Exception:
        pass
    return "dark"


def tokens_for(name: str) -> dict[str, Any]:
    return PALETTES.get(name, DARK)


def build_qss(theme: str = "dark") -> str:
    """Build the application stylesheet for a concrete theme name."""
    t = tokens_for(theme)
    is_cyber = theme == "cyber"
    is_light = theme == "light"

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
    chat_user_bg = t.get("chat_user_bg", surface_recessed)
    chat_user_border = t.get("chat_user_border", border_strong)
    chat_tool_bg = t.get("chat_tool_bg", surface_recessed)
    chat_tool_border = t.get("chat_tool_border", border_subtle)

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
        r_xs, r_sm, r_md, r_lg, r_xl, r_pill = 2, 4, 6, 8, 10, 9999
    else:
        _r = RADIUS
        r_xs, r_sm, r_md, r_lg, r_xl, r_pill = _r["xs"], _r["sm"], _r["md"], _r["lg"], _r["xl"], _r["pill"]

    return f"""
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

/* Message bubbles */
QFrame#kali-message-bubble-3d {{
    border-radius: {r_lg}px;
    border: 1px solid transparent;
}}
QFrame#kali-message-bubble-3d[kind="user"] {{
    background: {chat_user_bg};
    border-color: {chat_user_border};
}}
QFrame#kali-message-bubble-3d[kind="assistant"] {{
    background: transparent;
    border-color: transparent;
}}
QFrame#kali-message-bubble-3d[kind="tool"] {{
    background: {chat_tool_bg};
    border-color: {chat_tool_border};
    border-radius: {r_sm}px;
}}
QFrame#kali-message-bubble-3d[kind="error"] {{
    background: {error_tint};
    border-color: {error_55};
}}

/* Message body text */
QLabel#kali-message-body {{
    color: {t["text"]};
    font-size: 10pt;
    line-height: 1.6;
}}
QFrame#kali-message-bubble-inner {{
    background: transparent;
    border: none;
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
    padding: 4px 10px;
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
    padding: 0 8px;
    font-size: 7.5pt;
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel#usageIndicator,
QStatusBar QLabel#costIndicator,
QStatusBar QLabel#modelIndicator,
QStatusBar QLabel#projectIndicator,
QStatusBar QLabel#agentIndicator,
QStatusBar QLabel#cursorIndicator,
QStatusBar QLabel#langIndicator {{
    color: {t["text_muted"]};
    padding: 0 8px;
    font-family: {MONO_STACK};
    font-size: 7.5pt;
}}
QStatusBar QLabel#costIndicator,
QStatusBar QLabel#modelIndicator,
QStatusBar QLabel#usageIndicator,
QStatusBar QLabel#agentIndicator,
QStatusBar QLabel#cursorIndicator,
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
QTabWidget#editorTabs::pane, QTabWidget#editorTabsB::pane {{
    border: none;
    background: {t["editor_bg"]};
}}
QTabWidget#editorTabs QTabBar, QTabWidget#editorTabsB QTabBar {{
    background: {t["sidebar"]};
}}
QTabWidget#editorTabs QTabBar::tab, QTabWidget#editorTabsB QTabBar::tab {{
    background: {t["sidebar"]};
    color: {t["text_muted"]};
    border: none;
    border-top: 1px solid transparent;
    padding: 6px 12px 5px 12px;
}}
QTabWidget#editorTabs QTabBar::tab:hover:!selected, QTabWidget#editorTabsB QTabBar::tab:hover:!selected {{
    color: {t["text"]};
}}
QTabBar#editorTabBar::tab:selected {{
    background: {t["editor_bg"]};
}}
QTabWidget#editorTabs QTabBar::tab:selected, QTabWidget#editorTabsB QTabBar::tab:selected {{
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

/* Chat panel */
QWidget#chatPanel {{
    background: {t["bg"]};
}}
QFrame#chatHeaderBar {{
    background: {t["surface"]};
    border-bottom: 1px solid {t["border"]};
    border-radius: 0px;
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

/* Message bubbles: Qoder-style — solid tinted user bubble, assistant
   text sits directly on the canvas */
QFrame#kali-message-bubble-3d {{
    border-radius: {r_lg}px;
}}
QFrame#kali-message-bubble-3d[kind="user"] {{
    background: {t["chat_user_bg"]};
    border: 1px solid {t["chat_user_border"]};
}}
QFrame#kali-message-bubble-3d[kind="assistant"] {{
    background: transparent;
    border: 1px solid transparent;
}}

/* Empty state: centered card with a calm hero */
QFrame#kali-empty-card {{
    background: {surface_raised};
    border: 1px solid {t["border"]};
    border-top-color: {top_bevel};
    border-radius: {r_xl}px;
}}
QLabel#kali-text-hero {{
    color: {t["accent_soft"]};
    letter-spacing: 0.4px;
}}

/* Chips and primary action: a touch more presence */
QLabel#kali-chip-3d {{
    padding: 2px 9px;
}}
QPushButton#kali-btn-primary-3d, QToolButton#kali-btn-primary-3d {{
    padding: 7px 18px;
}}

/* Execution trace: one collapsed group per assistant turn (D5/G8) */
QFrame#kali-trace-3d {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-top-color: {top_bevel};
    border-radius: {r_md}px;
}}
QToolButton#kali-trace-header {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-radius: {r_sm}px;
    padding: 3px 6px;
    font-size: 9pt;
    font-weight: 600;
    text-align: left;
}}
QToolButton#kali-trace-header:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QWidget#kali-trace-body {{
    background: transparent;
    border: none;
}}

/* Streaming indicator: muted italic line under the assistant turn */
QLabel#kali-streaming-label {{
    background: transparent;
    color: {t["text_faint"]};
    font-style: italic;
    font-size: 9pt;
    padding: 2px 4px;
}}

/* Circular accent send button (Qoder composer) */
QPushButton#kali-btn-send {{
    background: {t["accent"]};
    color: {primary_fg};
    border: none;
    border-radius: 16px;
    font-size: 13pt;
    font-weight: 700;
    padding: 0;
}}
QPushButton#kali-btn-send:hover:!disabled {{
    background: {t["accent_soft"]};
}}
QPushButton#kali-btn-send:pressed:!disabled {{
    background: {t["accent_strong"]};
}}
QPushButton#kali-btn-send:disabled {{
    background: {t["surface_alt"]};
    color: {t["text_faint"]};
}}

/* Stop: red square, visually distinct while a run is active */
QPushButton#kali-btn-stop {{
    background: {error_tint};
    color: {t["error"]};
    border: 1px solid {error_50};
    border-radius: {r_sm}px;
    font-weight: 600;
    font-size: 9pt;
    padding: 7px 14px;
    min-height: 20px;
}}
QPushButton#kali-btn-stop:hover:!disabled {{
    background: {error_12};
    border-color: {t["error"]};
}}
QPushButton#kali-btn-stop:pressed:!disabled {{
    background: {error_35};
}}
QPushButton#kali-btn-stop:disabled {{
    background: transparent;
    color: {t["text_faint"]};
    border-color: {t["border"]};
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
   Chat slim status strip + selector row
   ====================================================== */
QFrame#kali-status-strip {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QFrame#chatHeaderBar {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QLabel#chatHeaderTitle {{
    color: {t["text"]};
    font-size: 10pt;
    font-weight: 600;
}}
QToolButton#kali-strip-btn:checked {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
}}
QLabel#kali-strip-label {{
    background: transparent;
    color: {t["text_faint"]};
    font-size: 8pt;
}}
QToolButton#kali-strip-btn {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {r_sm}px;
    padding: 1px 5px;
    font-size: 8pt;
}}
QToolButton#kali-strip-btn:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QFrame#kali-selector-row {{
    background: transparent;
}}
QFrame#chatWorkspaceFooter {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {r_md}px;
}}
QToolButton#chatFooterPill {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-radius: {r_sm}px;
    padding: 3px 8px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QToolButton#chatFooterPill:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton#kali-pill-btn {{
    background: {t["surface"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 9pt;
    font-weight: 600;
}}
QToolButton#kali-pill-btn:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["accent_soft"]};
}}
QToolButton#kali-pill-btn:checked {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
    border-color: {accent_25};
}}
QToolButton#kali-pill-btn[state="busy"] {{
    color: {t["warning"]};
    border-color: {t["warning"]};
}}
QToolButton#kali-pill-btn[state="warn"] {{
    color: {t["error"]};
    border-color: {t["error"]};
}}
QToolButton#kali-pill-btn[state="done"] {{
    color: {t["success"]};
    border-color: {t["success"]};
}}
QComboBox#kali-pill-combo {{
    background: {t["surface"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: 10px;
    padding: 2px 8px;
    font-size: 9pt;
    font-weight: 600;
    min-height: 18px;
}}
QComboBox#kali-pill-combo:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["accent_soft"]};
}}
QComboBox#kali-pill-combo::drop-down {{
    border: none;
    width: 16px;
}}
QComboBox#kali-pill-combo QAbstractItemView {{
    background: {t["panel"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    selection-background-color: {accent_subtle};
    selection-color: {t["text"]};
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
QWidget#railSpacer {{
    background: transparent;
}}
QToolBar#dockRail {{
    background: {t["sidebar"]};
    border: none;
    border-left: 1px solid {t["border"]};
    padding: 4px 0;
    spacing: 2px;
}}
QToolButton#dockRailButton {{
    background: transparent;
    color: {t["text_faint"]};
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    font-size: 11pt;
    padding: 0;
}}
QToolButton#dockRailButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton#dockRailButton:checked {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
    border-color: {accent_25};
}}
QWidget#dockRailPad {{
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
    padding: 2px 7px;
}}
QToolButton#dockTitleButton:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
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
{cyber_extra}
"""
