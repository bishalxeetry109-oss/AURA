"""Workbench panel views — content bodies of the secondary bottom-panel tabs.

Ports, Git details, Tasks & Tests and the Debug Console share the bottom dock
frame; this layer gives their content bodies the same quiet glass language:
summary headers, hoverable list/tree rows, recessed mono output wells and a
prompt row for the debug console.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.materials import material_for
from aura.ui.theme.palettes import LIGHT_THEMES, _mix_hex
from aura.ui.theme.qss.glass import glass_tokens


def panel_views_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    g = glass_tokens(theme, t)
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    editor_bg = t["editor_bg"]
    surface = str(t.get("surface") or t.get("bg") or "#191a1f")
    surface_alt = str(t.get("surface_alt") or surface)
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
    accent_10 = _rgba(accent, 0.10)
    accent_20 = _rgba(accent, 0.20)
    accent_45 = _rgba(accent, 0.45)

    well_bottom = _mix_hex(editor_bg, surface_alt, 0.35 if light else 0.18)
    row_bg = _mix_hex(surface, "#ffffff", 0.30 if light else 0.03)

    return f"""
/* ======================================================
   Workbench panel views — Ports, Git details, Tasks, Debug Console
   ====================================================== */

/* ---- Panel summary headers --------------------------------------- */
QWidget#portsPanel QLabel#kali-text-muted,
QWidget#gitDetailsPanel QLabel#kali-text-muted,
QWidget#tasksPanel QLabel#kali-text-muted {{
    color: {text};
    background: transparent;
    font-size: 8.75pt;
    font-weight: 600;
}}

/* ---- List and tree bodies ---------------------------------------- */
QTreeWidget#portsTree,
QTreeWidget#testsTree,
QListWidget#tasksList {{
    background: transparent;
    border: none;
    outline: 0;
    color: {text};
    font-size: 8.75pt;
}}
QTreeWidget#portsTree::item,
QTreeWidget#testsTree::item,
QListWidget#tasksList::item {{
    padding: 4px 8px;
    border-radius: 6px;
}}
QTreeWidget#portsTree::item:hover,
QTreeWidget#testsTree::item:hover,
QListWidget#tasksList::item:hover {{
    background: {accent_10};
}}
QTreeWidget#portsTree::item:selected,
QTreeWidget#testsTree::item:selected,
QListWidget#tasksList::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {accent_20}, stop:1 {accent_10});
    color: {text};
}}
QTreeWidget#portsTree QHeaderView::section,
QTreeWidget#testsTree QHeaderView::section {{
    background: {row_bg};
    color: {muted};
    border: none;
    border-bottom: 1px solid {stroke_soft};
    padding: 5px 8px;
    font-size: 8pt;
    font-weight: 600;
}}

/* ---- Output wells ------------------------------------------------- */
QPlainTextEdit#tasksOutput,
QPlainTextEdit#gitDetailsBody,
QTextEdit#gitDetailsBody,
QPlainTextEdit#debugConsoleOutput {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {editor_bg}, stop:1 {well_bottom});
    color: {text};
    border: none;
    border-top: 1px solid {stroke_soft};
    padding: 8px 10px;
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 8.75pt;
    selection-background-color: {t.get("selection", accent)};
    selection-color: {text};
}}
QPlainTextEdit#gitDetailsBody,
QTextEdit#gitDetailsBody {{
    background: {editor_bg};
}}
QPlainTextEdit#debugConsoleOutput {{
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 10px;
    margin: 6px 6px 0 6px;
}}

/* ---- Debug console prompt row ------------------------------------ */
QFrame#debugConsoleInputRow {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 10px;
    margin: 6px;
}}
QLabel#debugConsolePrompt {{
    color: {accent_soft};
    background: transparent;
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 11pt;
    font-weight: 700;
}}
QLineEdit#debugConsoleInput {{
    background: transparent;
    border: none;
    color: {text};
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 8.75pt;
    padding: 2px 0;
}}
QLineEdit#debugConsoleInput:focus {{
    border: none;
}}

/* ---- Task history combo ------------------------------------------ */
QComboBox#tasksHistoryCombo {{
    background: {row_bg};
    border: 1px solid {stroke_soft};
    border-radius: 8px;
    color: {text};
    padding: 3px 10px;
    min-width: 120px;
}}
QComboBox#tasksHistoryCombo:hover {{
    border-color: {accent_45};
}}
QComboBox#tasksHistoryCombo::drop-down {{
    border: none;
    width: 18px;
}}

/* ---- Hunk staging dialog ----------------------------------------- */
QDialog#hunkDialog QScrollArea,
QDialog#hunkDialog QScrollArea > QWidget > QWidget,
QDialog#hunkDialog QWidget#qt_scrollarea_viewport {{
    background: transparent;
    border: none;
}}
QFrame#hunkDialogHeader {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {stroke_soft};
}}
QFrame#hunkRow {{
    background: {row_bg};
    border: 1px solid {stroke_soft};
    border-radius: 9px;
}}
QFrame#hunkRow:hover {{
    border-color: {accent_45};
}}
QFrame#hunkRow QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
}}
QLabel#hunkHeader {{
    color: {text};
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 8.5pt;
    font-weight: 600;
}}
QLabel#hunkPreview {{
    color: {muted};
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 8pt;
}}
"""
