"""KALI Glass component layer: styles for the reusable UI-01 primitives.

Appended after the theme layers so the shared components
(``aura.ui.widgets.glass``) render consistently in every palette, with or
without the Aurora Glass effects layer.
"""
from __future__ import annotations

from typing import Any


def component_qss(t: dict[str, Any]) -> str:
    """Stylesheet rules for the design-system widgets."""
    accent = t["accent"]
    text = t["text"]
    muted = t["text_muted"]
    faint = t["text_faint"]
    border = t["border"]
    surface = t["surface"]
    raised = t.get("surface_raised", t["surface_alt"])
    recessed = t.get("surface_recessed", t["surface_alt"])
    hover = t["surface_hover"]
    success = t["success"]
    warning = t["warning"]
    error = t["error"]
    return f"""
/* ======================================================
   KALI Glass components (UI-01 design system)
   ====================================================== */
QFrame#glassPanel {{
    background: {surface};
    border: 1px solid {border};
    border-radius: 10px;
}}
QFrame#glassPanel[level="2"] {{
    background: {raised};
}}
QFrame#glassPanel[level="3"] {{
    background: {raised};
    border-color: {muted};
    border-radius: 12px;
}}
QFrame#glassPanel[level="4"] {{
    background: {raised};
    border: 1px solid {accent};
    border-radius: 14px;
}}
QLabel#glassPanelTitle {{
    color: {text};
    font-size: 9.5pt;
    font-weight: 600;
}}
QLabel#glassPanelSubtitle {{
    color: {muted};
    font-size: 8.5pt;
}}
QFrame#glassCard {{
    background: {surface};
    border: 1px solid {border};
    border-radius: 10px;
}}
QFrame#glassCard[elevated="true"] {{
    background: {raised};
}}
QFrame#glassCard[hovered="true"] {{
    background: {hover};
    border-color: {accent};
}}
QFrame#glassToolbar {{
    background: {recessed};
    border: 1px solid {border};
    border-radius: 8px;
}}
QPushButton#glassButton {{
    background: {raised};
    color: {text};
    border: 1px solid {border};
    border-radius: 7px;
    padding: 6px 12px;
    font-size: 9pt;
    font-weight: 600;
}}
QPushButton#glassButton:hover {{
    background: {hover};
}}
QPushButton#glassButton[variant="primary"] {{
    background: {accent};
    color: #ffffff;
    border-color: {accent};
}}
QPushButton#glassButton[variant="ghost"] {{
    background: transparent;
    border-color: transparent;
    color: {muted};
}}
QPushButton#glassButton[variant="danger"] {{
    background: transparent;
    border-color: {error};
    color: {error};
}}
QPushButton#glassButton:disabled {{
    color: {faint};
    background: {recessed};
    border-color: {border};
}}
QToolButton#glassIconButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 4px;
}}
QToolButton#glassIconButton:hover {{
    background: {hover};
    border-color: {border};
}}
QToolButton#glassIconButton:checked {{
    background: {recessed};
    border-color: {accent};
}}
QLineEdit#glassInput {{
    background: {recessed};
    color: {text};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {accent};
}}
QLineEdit#glassInput:focus {{
    border-color: {accent};
}}
QPushButton#glassTab {{
    background: transparent;
    color: {muted};
    border: none;
    border-bottom: 2px solid transparent;
    padding: 6px 10px;
    font-size: 9pt;
}}
QPushButton#glassTab:hover {{
    color: {text};
}}
QPushButton#glassTab:checked {{
    color: {text};
    border-bottom-color: {accent};
}}
QFrame#glassDivider {{
    background: {border};
    border: none;
}}
QLabel#glassBadge {{
    background: {recessed};
    color: {muted};
    border: 1px solid {border};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 600;
}}
QLabel#glassBadge[tone="accent"] {{
    color: {accent};
    border-color: {accent};
}}
QLabel#glassBadge[tone="success"] {{
    color: {success};
    border-color: {success};
}}
QLabel#glassBadge[tone="warning"] {{
    color: {warning};
    border-color: {warning};
}}
QLabel#glassBadge[tone="error"] {{
    color: {error};
    border-color: {error};
}}
QDialog#glassDialog {{
    background: {raised};
    border: 1px solid {border};
    border-radius: 12px;
}}
QLabel#glassDialogTitle {{
    color: {text};
    font-size: 11pt;
    font-weight: 600;
}}
QLabel#glassDialogBody {{
    color: {muted};
    font-size: 9pt;
}}
QComboBox#glassDropdown {{
    background: {recessed};
    color: {text};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 5px 10px;
}}
QComboBox#glassDropdown:focus {{
    border-color: {accent};
}}
QFrame#glassNotification {{
    background: {raised};
    border: 1px solid {border};
    border-left: 3px solid {accent};
    border-radius: 10px;
}}
QFrame#glassPopover {{
    background: {raised};
    border: 1px solid {border};
    border-radius: 12px;
}}
QToolButton#titleStatusChip {{
    background: {recessed};
    color: {muted};
    border: 1px solid {border};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
}}
QToolButton#titleStatusChip:hover {{
    color: {text};
    border-color: {accent};
}}
QFrame#editorToolbar {{
    background: {recessed};
    border: none;
    border-bottom: 1px solid {border};
}}
QLabel#editorToolbarLabel {{
    color: {muted};
    font-size: 8pt;
}}
QToolButton#editorToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 3px;
}}
QToolButton#editorToolButton:hover {{
    background: {hover};
    border-color: {border};
}}
QToolButton#editorToolButton:checked {{
    background: {recessed};
    border-color: {accent};
}}
QFrame#editorToolbarSeparator {{
    background: {border};
    border: none;
}}
QLabel#kali-chip-3d[compat="success"] {{
    color: {success};
    border-color: {success};
}}
QLabel#kali-chip-3d[compat="warning"] {{
    color: {warning};
    border-color: {warning};
}}
"""
