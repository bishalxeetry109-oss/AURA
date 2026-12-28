"""Agent dock stylesheet — single source of truth for the chat surface.

Appended after every other layer in ``build_qss`` so these rules are the final
word for the agent dock. Keeps the existing object names (``kali-*-3d``) so
widget code and tests stay untouched while the look moves to the Capy-style
glass/rail grammar.
"""

from __future__ import annotations

from typing import Any

from aura.ui.theme.palettes import LIGHT_THEMES

CHAT_COLUMN_MAX = 780


def _rgba(hex_color: str, alpha: float) -> str:
    clean = hex_color.lstrip("#")
    if len(clean) == 3:
        clean = "".join(ch * 2 for ch in clean)
    r, g, b = (int(clean[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {alpha:.3f})"


AMBIENT: dict[str, dict[str, Any]] = {
    "dark": {
        "canvas": "#08090e",
        "glows": (
            (0.86, 0.02, 0.64, "#4d6bff", 0.16),
            (0.04, 0.98, 0.54, "#8b5cf6", 0.12),
            (0.00, 0.00, 0.34, "#22d3ee", 0.07),
            (0.46, 0.56, 0.42, "#4d6bff", 0.045),
            (0.96, 0.86, 0.36, "#a855f7", 0.06),
        ),
        "beams": (
            (0.16, -0.05, 1.25, 0.22, 24.0, "#4d6bff", 0.060),
            (0.72, -0.10, 1.05, 0.18, -18.0, "#8b5cf6", 0.052),
            (0.42, 1.05, 1.15, 0.16, 14.0, "#22d3ee", 0.030),
        ),
        "grid": ("#ffffff", 0.014),
        "vignette": 0.32,
        "aurora": ("#4d6bff", "#8b5cf6", "#22d3ee"),
        "rim": ("#6c94f5", 0.55, 0.16),
    },
    "cursor": {
        "canvas": "#090a0f",
        "glows": (
            (0.86, 0.02, 0.64, "#4d6bff", 0.14),
            (0.04, 0.98, 0.54, "#8b5cf6", 0.10),
            (0.00, 0.00, 0.34, "#22d3ee", 0.055),
            (0.50, 0.55, 0.40, "#4d6bff", 0.04),
            (0.96, 0.86, 0.36, "#a855f7", 0.05),
        ),
        "beams": (
            (0.16, -0.05, 1.25, 0.20, 24.0, "#4d6bff", 0.052),
            (0.72, -0.10, 1.05, 0.16, -18.0, "#8b5cf6", 0.046),
        ),
        "grid": ("#ffffff", 0.013),
        "vignette": 0.30,
        "aurora": ("#4d6bff", "#8b5cf6", "#22d3ee"),
        "rim": ("#6c94f5", 0.50, 0.14),
    },
    "cyber": {
        "canvas": "#04070d",
        "glows": (
            (0.86, 0.02, 0.64, "#22d3ee", 0.15),
            (0.04, 0.98, 0.54, "#8b5cf6", 0.12),
            (0.00, 0.00, 0.34, "#4d6bff", 0.06),
            (0.50, 0.55, 0.42, "#00f0ff", 0.04),
            (0.96, 0.86, 0.36, "#7b2fff", 0.06),
        ),
        "beams": (
            (0.14, -0.05, 1.25, 0.20, 24.0, "#00f0ff", 0.055),
            (0.72, -0.10, 1.05, 0.16, -18.0, "#7b2fff", 0.055),
        ),
        "grid": ("#22d3ee", 0.015),
        "vignette": 0.36,
        "aurora": ("#22d3ee", "#8b5cf6", "#00f0ff"),
        "rim": ("#00f0ff", 0.60, 0.18),
    },
    "aurora": {
        "canvas": "#08081a",
        "glows": (
            (0.86, 0.02, 0.66, "#7c6cff", 0.19),
            (0.04, 0.98, 0.56, "#c06bff", 0.14),
            (0.00, 0.00, 0.36, "#33e1ff", 0.085),
            (0.48, 0.56, 0.44, "#7c6cff", 0.05),
            (0.96, 0.86, 0.38, "#ff5fc8", 0.075),
        ),
        "beams": (
            (0.16, -0.05, 1.25, 0.22, 24.0, "#7c6cff", 0.070),
            (0.72, -0.10, 1.05, 0.18, -18.0, "#c06bff", 0.060),
            (0.42, 1.05, 1.15, 0.16, 14.0, "#33e1ff", 0.035),
        ),
        "grid": ("#d8d4ff", 0.017),
        "vignette": 0.34,
        "aurora": ("#7c6cff", "#c06bff", "#33e1ff"),
        "rim": ("#c06bff", 0.60, 0.18),
    },
    "kali": {
        "canvas": "#070910",
        "glows": (
            (0.86, 0.02, 0.66, "#8b7cff", 0.18),
            (0.04, 0.98, 0.56, "#38bdf8", 0.13),
            (0.00, 0.00, 0.36, "#26d9c8", 0.08),
            (0.48, 0.56, 0.44, "#8b7cff", 0.045),
            (0.96, 0.86, 0.38, "#38bdf8", 0.07),
        ),
        "beams": (
            (0.16, -0.05, 1.25, 0.22, 24.0, "#8b7cff", 0.065),
            (0.72, -0.10, 1.05, 0.18, -18.0, "#38bdf8", 0.055),
            (0.42, 1.05, 1.15, 0.16, 14.0, "#26d9c8", 0.032),
        ),
        "grid": ("#c8ceff", 0.016),
        "vignette": 0.34,
        "aurora": ("#8b7cff", "#38bdf8", "#26d9c8"),
        "rim": ("#8b7cff", 0.60, 0.18),
    },
    "nord": {
        "canvas": "#171a21",
        "glows": (
            (0.86, 0.02, 0.64, "#88c0d0", 0.14),
            (0.04, 0.98, 0.54, "#5e81ac", 0.12),
            (0.00, 0.00, 0.34, "#8fbcbb", 0.06),
            (0.50, 0.55, 0.40, "#81a1c1", 0.04),
            (0.96, 0.86, 0.36, "#b48ead", 0.05),
        ),
        "beams": (
            (0.16, -0.05, 1.25, 0.20, 24.0, "#88c0d0", 0.05),
            (0.72, -0.10, 1.05, 0.16, -18.0, "#5e81ac", 0.045),
            (0.42, 1.05, 1.15, 0.16, 14.0, "#b48ead", 0.028),
        ),
        "grid": ("#d8dee9", 0.015),
        "vignette": 0.28,
        "aurora": ("#88c0d0", "#81a1c1", "#b48ead"),
        "rim": ("#88c0d0", 0.52, 0.15),
    },
    "obsidian": {
        "canvas": "#08080c",
        "glows": (
            (0.86, 0.02, 0.64, "#e5b567", 0.15),
            (0.04, 0.98, 0.54, "#8b5cf6", 0.13),
            (0.00, 0.00, 0.34, "#22d3ee", 0.06),
            (0.50, 0.55, 0.40, "#e5b567", 0.04),
            (0.96, 0.86, 0.36, "#22d3ee", 0.05),
        ),
        "beams": (
            (0.16, -0.05, 1.25, 0.22, 24.0, "#e5b567", 0.055),
            (0.72, -0.10, 1.05, 0.18, -18.0, "#8b5cf6", 0.045),
            (0.42, 1.05, 1.15, 0.16, 14.0, "#22d3ee", 0.030),
        ),
        "grid": ("#f0dfc0", 0.016),
        "vignette": 0.36,
        "aurora": ("#e5b567", "#8b5cf6", "#22d3ee"),
        "rim": ("#e5b567", 0.55, 0.16),
    },
    "light": {
        "canvas": "#f3f5fa",
        "glows": (
            (0.86, 0.02, 0.64, "#3c6ff0", 0.065),
            (0.04, 0.98, 0.54, "#8b5cf6", 0.050),
            (0.00, 0.00, 0.34, "#22d3ee", 0.030),
            (0.50, 0.55, 0.40, "#3c6ff0", 0.022),
            (0.96, 0.86, 0.36, "#a855f7", 0.032),
        ),
        "beams": (
            (0.16, -0.05, 1.25, 0.22, 24.0, "#3c6ff0", 0.026),
            (0.72, -0.10, 1.05, 0.18, -18.0, "#8b5cf6", 0.022),
        ),
        "grid": ("#17181c", 0.018),
        "vignette": 0.0,
        "aurora": ("#3c6ff0", "#8b5cf6", "#22d3ee"),
        "rim": ("#3c6ff0", 0.30, 0.10),
    },
    "solar": {
        "canvas": "#f6f0e6",
        "glows": (
            (0.86, 0.02, 0.64, "#d97706", 0.070),
            (0.04, 0.98, 0.54, "#e1574c", 0.050),
            (0.00, 0.00, 0.34, "#2a9d8f", 0.030),
            (0.50, 0.55, 0.40, "#d97706", 0.022),
            (0.96, 0.86, 0.36, "#e1574c", 0.032),
        ),
        "beams": (
            (0.16, -0.05, 1.25, 0.22, 24.0, "#d97706", 0.026),
            (0.72, -0.10, 1.05, 0.18, -18.0, "#2a9d8f", 0.022),
        ),
        "grid": ("#3a2f1e", 0.018),
        "vignette": 0.0,
        "aurora": ("#d97706", "#e1574c", "#2a9d8f"),
        "rim": ("#d97706", 0.30, 0.10),
    },
    "sakura": {
        "canvas": "#fbf4f6",
        "glows": (
            (0.86, 0.02, 0.64, "#e0467a", 0.070),
            (0.04, 0.98, 0.54, "#a855f7", 0.050),
            (0.00, 0.00, 0.34, "#6366f1", 0.030),
            (0.50, 0.55, 0.40, "#e0467a", 0.022),
            (0.96, 0.86, 0.36, "#a855f7", 0.032),
        ),
        "beams": (
            (0.16, -0.05, 1.25, 0.22, 24.0, "#e0467a", 0.026),
            (0.72, -0.10, 1.05, 0.18, -18.0, "#6366f1", 0.022),
        ),
        "grid": ("#4a2a38", 0.018),
        "vignette": 0.0,
        "aurora": ("#e0467a", "#a855f7", "#6366f1"),
        "rim": ("#e0467a", 0.30, 0.10),
    },
}


def ambient_spec(theme: str) -> dict[str, Any]:
    return AMBIENT.get(theme, AMBIENT["dark"])


def chat_qss(theme: str, t: dict[str, Any]) -> str:
    """Final agent-dock stylesheet, token-driven and theme-aware."""
    light = theme in LIGHT_THEMES
    accent = t["accent"]
    accent_soft = t["accent_soft"]
    text = t["text"]
    muted = t["text_muted"]
    faint = t["text_faint"]
    mono = t.get("mono_stack") or '"JetBrains Mono", "Cascadia Code", Consolas, monospace'

    # Glass grammar: translucent white on dark, frosted white on light.
    if light:
        glass_bg = "rgba(255, 255, 255, 0.72)"
        glass_border = "rgba(23, 24, 28, 0.08)"
        glass_hover = "rgba(255, 255, 255, 0.95)"
        recessed_bg = "rgba(23, 24, 28, 0.045)"
        code_bg = "#f0f2f6"
        code_bar = "rgba(23, 24, 28, 0.03)"
        accent_fg = "#ffffff"
        hairline = _rgba("#17181c", 0.07)
    else:
        glass_bg = "rgba(255, 255, 255, 0.025)"
        glass_border = "rgba(255, 255, 255, 0.07)"
        glass_hover = "rgba(255, 255, 255, 0.06)"
        recessed_bg = "rgba(0, 0, 0, 0.28)"
        code_bg = "#0b0c10"
        code_bar = "rgba(255, 255, 255, 0.02)"
        accent_fg = "#061018" if theme == "cyber" else "#ffffff"
        hairline = "rgba(255, 255, 255, 0.06)"

    accent_55 = _rgba(accent, 0.55)
    accent_35 = _rgba(accent, 0.35)
    accent_18 = _rgba(accent, 0.18)
    success = t["success"]
    error = t["error"]
    success_35 = _rgba(success, 0.35)
    error_35 = _rgba(error, 0.35)
    error_tint = _rgba(error, 0.10)

    return f"""
/* ======================================================
   Agent dock — Capy-style canvas (single source of truth)
   ====================================================== */
QDockWidget#dock_agent {{
    background: transparent;
    border-left: 1px solid {hairline};
}}
QDockWidget#dock_agent > QWidget {{
    background: transparent;
}}
QDockWidget#dock_agent QWidget#dockTitleBar {{
    background: transparent;
    border: none;
}}
QWidget#chatPanel {{
    background: transparent;
}}

/* ── Header: transparent overlay with a quiet hairline ─── */
QFrame#chatHeaderBar {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {hairline};
}}
QLabel#chatHeaderTitle {{
    color: {text};
    font-size: 10pt;
    font-weight: 600;
    padding-left: 4px;
}}
QLabel#chatHeaderMode {{
    color: {muted};
    background: {glass_bg};
    border: 1px solid {glass_border};
    border-radius: 999px;
    padding: 1px 8px;
    font-size: 8pt;
    font-weight: 600;
}}
QLabel#kali-strip-label {{
    background: transparent;
    color: {faint};
    font-size: 8.5pt;
}}
QToolButton#kali-strip-btn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 4px 6px;
    color: {muted};
}}
QToolButton#kali-strip-btn:hover {{
    background: {glass_hover};
    border-color: {glass_border};
    color: {text};
}}
QToolButton#kali-strip-btn:checked {{
    background: {accent_18};
    color: {accent_soft};
}}

/* ── Feed: transparent scroll surface ──────────────────── */
QScrollArea#kali-well-3d, QScrollArea#kali-well-3d::viewport,
QWidget#kali-chat-canvas {{
    background: transparent;
    border: none;
}}
QWidget#kiloSidebar, QWidget#kiloSidebarPages {{
    background: transparent;
}}
QFrame#chatComposerWrapper {{
    background: transparent;
    border: none;
}}

/* ── Message turns ─────────────────────────────────────── */
QFrame#kali-message-bubble-3d {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 0;
}}
/* Bubbles, tool cards and the composer paint their own 3D slab in
   chat_3d.ChatSlab; the QSS layer only reserves the shadow pad. */
QFrame#kali-message-bubble-3d[kind="user"] {{
    background: transparent;
    border: none;
}}
QFrame#kali-message-bubble-3d[kind="assistant"] {{
    background: transparent;
    border: 1px solid transparent;
}}
QFrame#kali-message-bubble-3d[kind="tool"] {{
    background: transparent;
    border: none;
}}
QFrame#kali-message-bubble-3d[kind="error"] {{
    background: transparent;
    border: none;
}}
QFrame#kali-message-bubble-inner {{
    background: transparent;
    border: none;
}}
QLabel#kali-message-body, QLabel#messageBody {{
    color: {text};
    font-size: 10.5pt;
}}
QLabel#chatTime, QLabel#chatHeaderBadge, QLabel#chatUserTime {{
    color: {faint};
    font-size: 8pt;
}}
QLabel#chatHeaderBadge {{
    padding-left: 2px;
}}
QLabel#chatEyebrow {{
    color: {text};
    font-size: 8.5pt;
    font-weight: 700;
}}
QLabel#msgAvatar {{
    border-radius: 9px;
    font-size: 9pt;
    font-weight: 700;
}}
QLabel#msgAvatar[kind="assistant"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent}, stop:0.65 #8b5cf6, stop:1 #22d3ee);
    color: #ffffff;
    border: none;
}}
QLabel#msgAvatar[kind="tool"] {{
    background: {glass_bg};
    color: {muted};
    border: 1px solid {glass_border};
}}
QLabel#msgAvatar[kind="error"] {{
    background: {error_tint};
    color: {error};
    border: 1px solid {error_35};
}}
QFrame#kali-message-bubble-3d QPushButton#kali-btn-ghost-3d {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: {faint};
    font-size: 8.5pt;
    padding: 3px 8px;
}}
QFrame#kali-message-bubble-3d QPushButton#kali-btn-ghost-3d:hover {{
    background: {glass_hover};
    border-color: {glass_border};
    color: {text};
}}

/* ── One glass card grammar for tool / thought / plan ──── */
QFrame#kali-card-3d, QFrame#planCard,
QFrame#toolCard, QFrame#thoughtCard, QFrame#taskCard, QFrame#approvalCard {{
    background: {glass_bg};
    border: 1px solid {glass_border};
    border-top-color: {glass_border};
    border-radius: 12px;
}}
#kali-tool-card-3d {{
    background: transparent;
    border: none;
}}
QFrame#toolCard[state="run"] {{
    background: {_rgba(accent, 0.055)};
    border-color: {accent_35};
}}
QFrame#toolCard[state="done"] {{
    background: {glass_bg};
    border-color: {success_35};
}}
QFrame#toolCard[state="fail"] {{
    background: {error_tint};
    border-color: {error_35};
}}
QPlainTextEdit#kali-tool-card-body, QTextEdit#verificationOutput {{
    background: {recessed_bg};
    border: 1px solid {glass_border};
    border-radius: 8px;
    color: {muted};
    font-family: {mono};
    font-size: 8.5pt;
    padding: 6px;
}}
#kali-tool-card-3d QLabel#kali-chip-3d {{
    background: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
}}
#kali-tool-card-3d QLabel#kali-text-muted {{
    color: {faint};
    font-family: {mono};
    font-size: 8.5pt;
}}
#kali-tool-card-3d QLabel#chatToolTitle {{
    font-size: 9.5pt;
    font-weight: 500;
}}

/* Trace: a rail, not a box */
QFrame#kali-trace-3d {{
    background: transparent;
    border: none;
    border-top-color: transparent;
    border-radius: 0;
}}
QToolButton#kali-trace-header {{
    background: transparent;
    border: none;
    color: {muted};
    font-size: 8.5pt;
    padding: 2px 2px;
    text-align: left;
}}
QToolButton#kali-trace-header:hover {{
    color: {text};
}}
QWidget#kali-trace-body {{
    background: transparent;
    border-left: 1px solid {glass_border};
}}

/* Fan-out + verification + checkpoints */
QFrame#kali-fanout-card-3d, QFrame#kali-verification-gate-3d {{
    background: transparent;
    border: none;
}}
QFrame#kali-checkpoint-bar-3d {{
    background: transparent;
    border: none;
}}
QFrame#kali-checkpoint-bar-3d QScrollArea,
QFrame#kali-checkpoint-bar-3d QScrollArea > QWidget > QWidget,
QFrame#kali-checkpoint-bar-3d QWidget#qt_scrollarea_viewport {{
    background: transparent;
    border: none;
}}
QPushButton#kali-btn-secondary-3d[variant="followup"] {{
    background: {glass_bg};
    color: {muted};
    border: 1px solid {glass_border};
    border-radius: 999px;
    padding: 4px 11px;
    font-size: 8.5pt;
    font-weight: 500;
}}
QPushButton#kali-btn-secondary-3d[variant="followup"]:hover {{
    background: {glass_hover};
    border-color: {accent_35};
    color: {text};
}}
QPushButton#kali-checkpoint-chip {{
    background: {glass_bg};
    border: 1px solid {glass_border};
    border-radius: 8px;
    color: {muted};
    font-size: 8pt;
    padding: 3px 8px;
}}
QPushButton#kali-checkpoint-chip:hover {{
    background: {glass_hover};
    color: {text};
}}

/* ── Code blocks: recessed mono surface ────────────────── */
QFrame#kali-code-block-3d {{
    background: {code_bg};
    border: 1px solid {glass_border};
    border-top-color: {glass_border};
    border-radius: 12px;
}}
QFrame#kali-code-block-titlebar {{
    background: {code_bar};
    border-bottom: 1px solid {glass_border};
    border-top-left-radius: 12px;
    border-top-right-radius: 12px;
}}
QLabel#kali-code-block-title {{
    color: {faint};
    font-family: {mono};
    font-size: 8.5pt;
    font-weight: 600;
}}
QFrame#kali-code-block-3d QTextEdit, QPlainTextEdit#kali-code-block-editor {{
    background: {code_bg};
    border: none;
    color: {text};
    font-family: {mono};
    font-size: 9pt;
    padding: 10px 12px;
}}

/* ── Chips + pills ─────────────────────────────────────── */
QLabel#kali-chip-3d {{
    background: {glass_bg};
    color: {muted};
    border: 1px solid {glass_border};
    border-radius: 999px;
    padding: 2px 9px;
    font-size: 8.5pt;
    font-weight: 500;
}}
QToolButton#kali-pill-btn, QComboBox#kali-pill-combo {{
    background: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 2px 7px;
    font-size: 8.5pt;
}}
QToolButton#kali-pill-btn:hover, QComboBox#kali-pill-combo:hover {{
    background: {glass_hover};
    border-color: {glass_border};
    color: {text};
}}

/* ── Composer: one floating card, toolbar inside ───────── */
#chatComposer {{
    background: transparent;
    border: none;
}}
#chatComposer[focused="true"] {{
    background: transparent;
    border: none;
}}
#chatComposer QPlainTextEdit#kali-input-3d {{
    background: transparent;
    border: none;
    color: {text};
    selection-background-color: {_rgba(accent, 0.35)};
    padding: 4px 2px;
    font-size: 10.5pt;
}}
#chatComposer QPlainTextEdit#kali-input-3d:focus {{
    background: transparent;
    border: none;
}}
#chatComposer QToolButton#kali-btn-ghost-3d,
#chatComposer QToolButton#kali-pill-btn,
#chatComposer QToolButton#kali-strip-btn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: {muted};
    padding: 3px 7px;
    font-size: 8.5pt;
}}
#chatComposer QToolButton#kali-btn-ghost-3d:hover,
#chatComposer QToolButton#kali-pill-btn:hover,
#chatComposer QToolButton#kali-strip-btn:hover {{
    background: {glass_hover};
    border-color: {glass_border};
    color: {text};
}}
QPushButton#kali-btn-send {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent_soft}, stop:1 {t["accent_strong"]});
    color: {accent_fg};
    border: none;
    border-radius: 16px;
    padding: 0;
}}
QPushButton#kali-btn-send:hover:!disabled {{
    background: {accent_soft};
}}
QPushButton#kali-btn-send:pressed:!disabled {{
    background: {t["accent_strong"]};
}}
QPushButton#kali-btn-send:disabled {{
    background: {glass_bg};
    color: {faint};
}}
QPushButton#kali-btn-stop {{
    background: {error_tint};
    color: {error};
    border: 1px solid {error_35};
    border-radius: 9px;
    font-weight: 600;
    font-size: 8.5pt;
    padding: 5px 12px;
}}
QFrame#chatWorkspaceFooter, QFrame#kali-selector-row {{
    background: transparent;
    border: none;
}}
QFrame#chatWorkspaceFooter {{
    border-top: 1px solid {glass_border};
}}
QToolButton#chatFooterPill {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: {faint};
    font-size: 8.5pt;
    padding: 2px 6px;
}}
QToolButton#chatFooterPill:hover {{
    background: {glass_hover};
    color: {text};
}}
QWidget#chatDetailsPanel {{
    background: {glass_bg};
    border: 1px solid {glass_border};
    border-radius: 12px;
}}
QLabel#composerHint {{
    color: {faint};
    font-size: 8pt;
    padding: 2px 0 0 0;
}}

/* ── Empty state: no card, just the hero ───────────────── */
QFrame#kali-empty-card {{
    background: transparent;
    border: none;
    border-top-color: transparent;
    border-radius: 0;
}}
QLabel#kali-text-hero {{
    color: {text};
    font-size: 17pt;
    font-weight: 700;
}}
QFrame#kali-empty-card QLabel#kali-chip-3d {{
    background: transparent;
    color: {faint};
    border: 1px solid {glass_border};
    border-radius: 6px;
    padding: 2px 7px;
    font-family: {mono};
    font-size: 8pt;
}}
QPushButton#starterCard {{
    background: {glass_bg};
    color: {text};
    border: 1px solid {glass_border};
    border-radius: 12px;
    padding: 9px 12px;
    font-size: 9pt;
    font-weight: 500;
    text-align: left;
}}
QPushButton#starterCard:hover {{
    background: {glass_hover};
    border-color: {accent_35};
}}
QPushButton#starterCard:pressed {{
    background: {accent_18};
}}
QLabel#emptyStateMark {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {accent}, stop:0.65 #8b5cf6, stop:1 #22d3ee);
    color: #ffffff;
    border: none;
    border-radius: 12px;
    font-size: 15pt;
    font-weight: 700;
}}

/* ── Typographic details for turns and steps ───────────── */
QLabel#chatEyebrow {{
    color: {text};
    font-size: 8.5pt;
    font-weight: 700;
}}
QLabel#chatToolTitle {{
    color: {text};
    font-size: 9.5pt;
    font-weight: 500;
}}
QLabel#chatThoughtTitle {{
    color: {muted};
    font-size: 9pt;
    font-style: italic;
}}
QFrame#kali-thought-3d {{
    background: transparent;
    border: none;
    border-left: 2px solid {_rgba(accent, 0.40)};
    border-radius: 0;
}}
QWidget#kali-trace-body {{
    background: transparent;
    border-left: 1px solid {glass_border};
}}

/* Streaming indicator */
QLabel#kali-streaming-label, QLabel#streamingLabel {{
    color: {faint};
    font-size: 9pt;
    font-style: italic;
    padding: 2px 4px;
}}

/* Model Settings dialog on the same glass/quiet language */
QDialog#modelDialog {{
    background: { "#f5f6fa" if light else "#0c0d12" };
}}
QDialog#modelDialog QFrame#dialogHeader {{
    background: transparent;
    border-bottom: 1px solid {glass_border};
}}
QDialog#modelDialog QScrollArea,
QDialog#modelDialog QScrollArea > QWidget > QWidget,
QDialog#modelDialog QWidget#qt_scrollarea_viewport {{
    background: transparent;
    border: none;
}}
QDialog#modelDialog QLabel {{
    color: {text};
}}
QDialog#modelDialog QLabel#mutedLabel {{
    color: {muted};
}}
QDialog#historyDialog {{
    background: { "#f5f6fa" if light else "#0c0d12" };
}}
QDialog#historyDialog QFrame#dialogHeader {{
    background: transparent;
    border-bottom: 1px solid {glass_border};
}}
QDialog#historyDialog QLabel {{
    color: {text};
}}
QDialog#historyDialog QLabel#mutedLabel {{
    color: {muted};
}}
QDialog#modelDialog QGroupBox {{
    background: {glass_bg};
    border: 1px solid {glass_border};
    border-top-color: {glass_border};
    border-radius: 12px;
    margin-top: 16px;
    padding: 16px 14px 12px 14px;
}}
QDialog#modelDialog QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
    color: {muted};
    background: transparent;
    font-size: 8pt;
    font-weight: 600;
}}
QDialog#modelDialog QLineEdit,
QDialog#modelDialog QComboBox,
QDialog#modelDialog QSpinBox,
QDialog#modelDialog QDoubleSpinBox {{
    background: {glass_bg};
    color: {text};
    border: 1px solid {glass_border};
    border-radius: 8px;
    padding: 5px 9px;
}}
QDialog#modelDialog QLineEdit:focus,
QDialog#modelDialog QComboBox:focus,
QDialog#modelDialog QSpinBox:focus,
QDialog#modelDialog QDoubleSpinBox:focus {{
    border-color: {accent_55};
}}
QDialog#modelDialog QPushButton#compactButton,
QDialog#modelDialog QPushButton[secondary="true"] {{
    background: {glass_bg};
    color: {text};
    border: 1px solid {glass_border};
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 8.5pt;
}}
QDialog#modelDialog QPushButton#compactButton:hover,
QDialog#modelDialog QPushButton[secondary="true"]:hover {{
    background: {glass_hover};
    border-color: {accent_35};
}}

/* Collapsible session-recovery group */
QFrame#recoveryGroup {{
    background: transparent;
    border: none;
}}
QToolButton#recoveryGroupHeader {{
    background: {glass_bg};
    color: {muted};
    border: 1px solid {glass_border};
    border-radius: 10px;
    padding: 6px 10px;
    font-size: 8.5pt;
    font-weight: 500;
    text-align: left;
}}
QToolButton#recoveryGroupHeader:hover {{
    background: {glass_hover};
    color: {text};
}}
QToolButton#recoveryGroupHeader:checked {{
    color: {text};
    border-color: {accent_35};
}}
QWidget#recoveryGroupBody {{
    background: transparent;
}}

/* Coding recovery cards: glass card, wrapped text, flowing actions */
QFrame#codingRecoveryCard {{
    background: {glass_bg};
    border: 1px solid {glass_border};
    border-radius: 12px;
}}
QLabel#codingRecoveryTitle {{
    color: {text};
    font-size: 9.5pt;
    font-weight: 600;
}}
QLabel#codingRecoveryDetails {{
    color: {muted};
    font-size: 8.5pt;
    font-family: {mono};
}}
QFrame#codingRecoveryCard QPushButton {{
    background: {glass_bg};
    color: {text};
    border: 1px solid {glass_border};
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 8.5pt;
    font-weight: 500;
}}
QFrame#codingRecoveryCard QPushButton:hover {{
    background: {glass_hover};
    border-color: {accent_35};
}}

/* Slim overlay-style scrollbar for the feed */
QScrollArea#kali-well-3d QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px 2px 2px 0;
}}
QScrollArea#kali-well-3d QScrollBar::handle:vertical {{
    background: {_rgba("#ffffff", 0.14) if not light else _rgba("#17181c", 0.18)};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollArea#kali-well-3d QScrollBar::handle:vertical:hover {{
    background: {_rgba("#ffffff", 0.24) if not light else _rgba("#17181c", 0.30)};
}}
QScrollArea#kali-well-3d QScrollBar::add-line:vertical,
QScrollArea#kali-well-3d QScrollBar::sub-line:vertical {{
    height: 0;
    background: none;
}}

/* Sessions rail riding on the ambient canvas */
QWidget#sessionsSidebar {{
    background: transparent;
    border-right: 1px solid {hairline};
}}
QLabel#sessionsHeader {{
    color: {muted};
    font-size: 7.5pt;
    font-weight: 700;
}}
QPushButton#sessionsNewButton {{
    background: {glass_bg};
    color: {text};
    border: 1px solid {glass_border};
    border-radius: 8px;
    padding: 5px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 500;
}}
QPushButton#sessionsNewButton:hover:!disabled {{
    background: {glass_hover};
}}
QLineEdit#sessionsSearch {{
    background: {glass_bg};
    color: {text};
    border: 1px solid {glass_border};
    border-radius: 8px;
    padding: 3px 8px;
    min-height: 22px;
    max-height: 24px;
    font-size: 8.5pt;
}}
QLineEdit#sessionsSearch:focus {{
    border-color: {accent_55};
}}
QWidget#sessionRow {{
    background: transparent;
    border-radius: 8px;
}}
QWidget#sessionRow[hovered="true"] {{
    background: {glass_hover};
}}
QWidget#sessionRow[active="true"] {{
    background: {accent_18};
}}
QWidget#sessionRow[active="true"] QFrame#sessionAccent {{
    background: {accent};
}}
QWidget#planSidebar {{
    background: transparent;
}}
QWidget#planSidebar QScrollArea,
QWidget#planSidebar QScrollArea > QWidget > QWidget,
QWidget#planSidebar QWidget#qt_scrollarea_viewport {{
    background: transparent;
    border: none;
}}
QFrame#planStepRow {{
    background: {glass_bg};
    border: 1px solid {glass_border};
    border-radius: 8px;
}}

/* Jump-to-latest pill floating over the feed */
QPushButton#jumpLatestBtn {{
    background: {glass_bg};
    color: {text};
    border: 1px solid {glass_border};
    border-radius: 999px;
    padding: 4px 12px;
    font-size: 8.5pt;
    font-weight: 500;
}}
QPushButton#jumpLatestBtn:hover {{
    background: {glass_hover};
    border-color: {accent_35};
}}

/* Visible keyboard focus across the agent dock */
QDockWidget#dock_agent QToolButton:focus,
QDockWidget#dock_agent QPushButton:focus,
QDockWidget#dock_agent QComboBox:focus {{
    border: 1px solid {accent_55};
}}
QPushButton#kali-btn-send:focus {{
    border: 2px solid {accent_soft};
}}
QWidget#sessionRow:focus {{
    border: 1px solid {accent_55};
}}

/* ── Sessions rail polish ──────────────────────────────── */
QWidget#sessionsSidebar QScrollArea,
QWidget#sessionsSidebar QScrollArea > QWidget > QWidget,
QWidget#sessionsSidebar QWidget#qt_scrollarea_viewport,
QWidget#sessionsScroll, QWidget#sessionsScrollContent {{
    background: transparent;
    border: none;
}}
QWidget#sessionsStickyHeader {{
    background: transparent;
    border-bottom: 1px solid {hairline};
}}
QLabel#sessionsCount, QLabel#sessionsFooterLabel, QLabel#sessionsVersion,
QLabel#sessionMeta, QLabel#sessionsSectionLabel {{
    color: {faint};
    font-size: 8pt;
}}
QLabel#sessionsSectionLabel {{
    font-weight: 700;
}}
QLabel#sessionTitle {{
    color: {text};
    font-size: 9pt;
    font-weight: 500;
}}
QPushButton#sessionsToolButton, QToolButton#sessionsToolButton,
QPushButton#sessionsCollapseButton, QToolButton#sessionsCollapseButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: {muted};
    padding: 3px 6px;
}}
QPushButton#sessionsToolButton:hover, QToolButton#sessionsToolButton:hover,
QPushButton#sessionsCollapseButton:hover, QToolButton#sessionsCollapseButton:hover {{
    background: {glass_hover};
    border-color: {glass_border};
    color: {text};
}}
QLabel#sessionsEmptyLabel {{
    color: {muted};
    font-size: 9pt;
}}
QPushButton#sessionsEmptyAction {{
    background: {accent_18};
    color: {accent_soft};
    border: 1px solid {accent_35};
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 8.5pt;
    font-weight: 500;
}}
QPushButton#sessionsEmptyAction:hover {{
    background: {_rgba(accent, 0.28)};
}}

/* ── Plan rail states ──────────────────────────────────── */
QFrame#planStepRow[state="completed"], QFrame#planStepRow[state="done"] {{
    border-color: {success_35};
}}
QFrame#planStepRow[state="in_progress"], QFrame#planStepRow[state="running"] {{
    border-color: {accent_35};
    background: {_rgba(accent, 0.06)};
}}

/* ── Conversation find bar ─────────────────────────────── */
QFrame#chatFindBar {{
    background: {glass_bg};
    border: 1px solid {glass_border};
    border-radius: 11px;
}}
QLineEdit#chatFindInput {{
    background: transparent;
    border: none;
    color: {text};
    font-size: 9.5pt;
    padding: 4px 2px;
}}
QLineEdit#chatFindInput:focus {{
    border: none;
}}
QLabel#chatFindCount {{
    color: {faint};
    font-size: 8.5pt;
    padding: 0 4px;
}}
QToolButton#chatFindButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: {muted};
    padding: 3px;
}}
QToolButton#chatFindButton:hover {{
    background: {glass_hover};
    border-color: {glass_border};
    color: {text};
}}
QFrame#kali-message-bubble-3d[search="match"] {{
    border-color: {accent_35};
    border-radius: 12px;
}}
QFrame#kali-message-bubble-3d[search="active"] {{
    border-color: {accent};
    border-radius: 12px;
    background: {_rgba(accent, 0.06)};
}}
QFrame#kali-tool-card-3d[search="match"],
QFrame#kali-thought-3d[search="match"],
QFrame#kali-code-block-3d[search="match"] {{
    border-color: {accent_35};
    border-radius: 12px;
}}
QFrame#kali-tool-card-3d[search="active"],
QFrame#kali-thought-3d[search="active"],
QFrame#kali-code-block-3d[search="active"] {{
    border-color: {accent};
    border-radius: 12px;
    background: {_rgba(accent, 0.06)};
}}
QFrame#kali-message-bubble-3d[selected="true"] {{
    border-color: {accent_55};
    border-radius: 12px;
    background: {_rgba(accent, 0.07)};
}}
"""
