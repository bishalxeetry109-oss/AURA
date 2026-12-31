"""Notification surface — the status-bar notification center dialog.

Toasts already had glass chrome; the notification center (opened from the
status bar) was still stock Qt: a flat dialog with plain rows. This layer
gives it the same glass language: a titled header with a count chip, kind-lit
notification cards, a quiet dismiss affordance and a framed footer.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.materials import material_for
from aura.ui.theme.palettes import LIGHT_THEMES, _mix_hex
from aura.ui.theme.qss.glass import glass_tokens


def notifications_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    g = glass_tokens(theme, t)
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    surface = str(t.get("surface") or t.get("bg") or "#191a1f")
    text = t["text"]
    muted = t["text_muted"]
    faint = t.get("text_faint") or muted
    success = str(t.get("success") or "#36a37a")
    warning = str(t.get("warning") or "#d8a54a")
    error = str(t.get("error") or "#df556b")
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
    accent_12 = _rgba(accent, 0.12)
    accent_35 = _rgba(accent, 0.35)
    error_12 = _rgba(error, 0.12)
    error_45 = _rgba(error, 0.45)
    dialog_bg = _mix_hex(surface, "#ffffff", 0.35 if light else 0.03)

    return f"""
/* ======================================================
   Notification surface — notification center dialog
   ====================================================== */

QDialog#notificationCenter {{
    background: {dialog_bg};
}}
QFrame#notificationCenterHeader,
QFrame#notificationCenterFooter {{
    background: transparent;
    border: none;
}}
QFrame#notificationCenterFooter {{
    border-top: 1px solid {stroke_soft};
    padding-top: 8px;
}}
QLabel#notificationCenterTitle {{
    color: {text};
    font-size: 13pt;
    font-weight: 600;
    background: transparent;
}}
QLabel#notificationCenterCount {{
    color: {accent_soft};
    background: {accent_12};
    border: 1px solid {accent_35};
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 8pt;
    font-weight: 600;
}}
QScrollArea#notificationCenterScroll,
QWidget#notificationCenterList {{
    background: transparent;
    border: none;
}}
QFrame#notificationCenterItem {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-left: 2px solid {accent};
    border-radius: 10px;
}}
QFrame#notificationCenterItem[kind="success"] {{
    border-left-color: {success};
}}
QFrame#notificationCenterItem[kind="warning"] {{
    border-left-color: {warning};
}}
QFrame#notificationCenterItem[kind="error"] {{
    border-left-color: {error};
}}
QLabel#notificationCenterItemTitle {{
    color: {text};
    font-size: 9pt;
    font-weight: 600;
    background: transparent;
}}
QLabel#notificationCenterItemBody {{
    color: {muted};
    font-size: 8.5pt;
    background: transparent;
}}
QLabel#notificationCenterItemTime {{
    color: {faint};
    font-size: 7.75pt;
    background: transparent;
}}
QToolButton#notificationCenterDismiss {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    color: {muted};
    font-size: 8.5pt;
}}
QToolButton#notificationCenterDismiss:hover {{
    background: {error_12};
    border-color: {error_45};
    color: {error};
}}
QLabel#notificationCenterEmpty {{
    color: {muted};
    font-size: 9pt;
    background: transparent;
}}
QPushButton#notificationCenterClear {{
    background: transparent;
    border: 1px solid {stroke_soft};
    border-radius: 8px;
    padding: 4px 12px;
    color: {text};
    font-weight: 600;
}}
QPushButton#notificationCenterClear:hover {{
    background: {error_12};
    border-color: {error_45};
    color: {error};
}}
QPushButton#notificationCenterClear:disabled {{
    color: {faint};
    border-color: {stroke_soft};
    background: transparent;
}}
"""
