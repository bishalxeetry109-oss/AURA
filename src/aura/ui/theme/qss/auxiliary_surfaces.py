"""Auxiliary surfaces — version diff dialog, terminal find bar, previews.

Smaller editor-adjacent surfaces that still had no stylesheet rules: the
timeline version-diff dialog, the in-terminal find bar, the markdown preview
tab and the shortcut-capture row in the keybindings editor.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.materials import material_for
from aura.ui.theme.palettes import LIGHT_THEMES, _mix_hex
from aura.ui.theme.qss.glass import glass_tokens


def auxiliary_surfaces_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    g = glass_tokens(theme, t)
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    editor_bg = t["editor_bg"]
    surface = str(t.get("surface") or t.get("bg") or "#191a1f")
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
    accent_35 = _rgba(accent, 0.35)
    accent_45 = _rgba(accent, 0.45)
    dialog_bg = _mix_hex(surface, "#ffffff", 0.35 if light else 0.03)
    header_left = _mix_hex(surface, accent, 0.12 if light else 0.10)

    return f"""
/* ======================================================
   Auxiliary surfaces — timeline diff, terminal find, previews
   ====================================================== */

/* ---- Timeline version diff dialog -------------------------------- */
QDialog#timelineDiffDialog {{
    background: {dialog_bg};
}}
QFrame#timelineDiffHeader {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {header_left}, stop:0.55 {surface}, stop:1 {surface});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 12px;
}}
QLabel#timelineDiffTitle {{
    color: {text};
    font-size: 13pt;
    font-weight: 600;
    background: transparent;
}}
QLabel#timelineDiffLabels {{
    color: {muted};
    background: transparent;
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 8.25pt;
}}
QTextEdit#timelineDiffView {{
    background: {editor_bg};
    color: {text};
    border: 1px solid {stroke_soft};
    border-radius: 10px;
    padding: 10px;
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 9pt;
    selection-background-color: {t.get("selection", accent)};
    selection-color: {text};
}}

/* ---- Terminal find bar ------------------------------------------- */
QWidget#terminalFindBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 10px;
}}
QLineEdit#terminalFindInput {{
    background: {editor_bg};
    border: 1px solid {stroke_soft};
    border-radius: 7px;
    padding: 3px 8px;
    color: {text};
    font-size: 8.75pt;
}}
QLineEdit#terminalFindInput:focus {{
    border-color: {accent_45};
}}

/* ---- Markdown preview tab ---------------------------------------- */
QTextBrowser#markdownPreview {{
    background: {editor_bg};
    color: {text};
    border: none;
    padding: 16px 22px;
    font-size: 10pt;
    selection-background-color: {t.get("selection", accent)};
    selection-color: {text};
}}

/* ---- Keybindings shortcut-capture row ---------------------------- */
QWidget#keybindingsCaptureRow {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 9px;
    padding: 4px 8px;
}}
QLabel#keybindingsCaptureLabel {{
    color: {muted};
    font-size: 8.5pt;
}}
QLineEdit#keybindingsCapture {{
    background: {editor_bg};
    border: 1px solid {accent_35};
    border-radius: 7px;
    padding: 3px 8px;
    color: {accent_soft};
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 8.5pt;
}}
/* ---- Launch card -------------------------------------------------- */
QLabel#splashSubtitle {{
    color: {muted};
    font-size: 9.5pt;
    background: transparent;
    border: none;
}}

/* ---- Keybindings dialog header ----------------------------------- */
QFrame#keybindingsHeader {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {stroke_soft};
    padding-bottom: 6px;
}}
QLabel#keybindingsSubtitle {{
    color: {muted};
    font-size: 8.5pt;
}}
"""
