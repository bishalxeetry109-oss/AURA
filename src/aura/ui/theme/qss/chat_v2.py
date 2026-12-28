"""Chat section v2 — cohesive polish layer for the whole agent dock.

Appended last so it can refine every chat surface without editing earlier
layers: header chrome, conversation feed, message bubbles, tool cards,
composer, selection bars, empty state and scrollbars.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.palettes import LIGHT_THEMES


def chat_v2_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    text = t["text"]
    muted = t["text_muted"]
    border = t.get("border", "rgba(255,255,255,0.10)")

    if light:
        header_top = "rgba(255, 255, 255, 0.90)"
        header_bottom = "rgba(245, 246, 250, 0.72)"
        user_a = _rgba(accent, 0.16)
        user_b = _rgba(accent, 0.08)
        user_border = _rgba(accent, 0.32)
        assistant_hover = "rgba(23, 24, 28, 0.035)"
        card_bg = "rgba(255, 255, 255, 0.72)"
        card_hover = "rgba(255, 255, 255, 0.94)"
        card_border = "rgba(23, 24, 28, 0.10)"
        scroll_handle = "rgba(23, 24, 28, 0.20)"
        scroll_mid = "rgba(23, 24, 28, 0.28)"
        scroll_hover = "rgba(23, 24, 28, 0.34)"
        scroll_hover_mid = "rgba(23, 24, 28, 0.42)"
        scroll_specular = "rgba(255, 255, 255, 0.80)"
        scroll_border = "rgba(23, 24, 28, 0.14)"
        dot_off = "rgba(23, 24, 28, 0.24)"
        dot_glow = _rgba(accent, 0.20)
        composer_edge = "rgba(23, 24, 28, 0.12)"
        composer_specular = "rgba(255, 255, 255, 0.95)"
        composer_top = "rgba(255, 255, 255, 0.92)"
        composer_bottom = "rgba(244, 245, 249, 0.86)"
        header_mode_bg = "rgba(23, 24, 28, 0.06)"
    else:
        header_top = "rgba(255, 255, 255, 0.055)"
        header_bottom = "rgba(0, 0, 0, 0.12)"
        user_a = _rgba(accent, 0.28)
        user_b = _rgba(accent, 0.12)
        user_border = _rgba(accent, 0.40)
        assistant_hover = "rgba(255, 255, 255, 0.035)"
        card_bg = "rgba(255, 255, 255, 0.035)"
        card_hover = "rgba(255, 255, 255, 0.075)"
        card_border = "rgba(255, 255, 255, 0.085)"
        scroll_handle = "rgba(255, 255, 255, 0.18)"
        scroll_mid = "rgba(255, 255, 255, 0.26)"
        scroll_hover = "rgba(255, 255, 255, 0.32)"
        scroll_hover_mid = "rgba(255, 255, 255, 0.42)"
        scroll_specular = "rgba(255, 255, 255, 0.34)"
        scroll_border = "rgba(255, 255, 255, 0.16)"
        dot_off = "rgba(255, 255, 255, 0.26)"
        dot_glow = _rgba(accent, 0.22)
        composer_edge = "rgba(255, 255, 255, 0.12)"
        composer_specular = "rgba(255, 255, 255, 0.20)"
        composer_top = "rgba(255, 255, 255, 0.075)"
        composer_bottom = "rgba(0, 0, 0, 0.16)"
        header_mode_bg = "rgba(255, 255, 255, 0.07)"

    accent_35 = _rgba(accent, 0.35)
    accent_55 = _rgba(accent, 0.55)
    accent_18 = _rgba(accent, 0.18)
    accent_08 = _rgba(accent, 0.08)

    return f"""
/* ======================================================
   Chat section v2 — header, feed, bubbles, composer
   ====================================================== */

QFrame#chatHeaderBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {header_top}, stop:1 {header_bottom});
    border: none;
    border-bottom: 1px solid {border};
}}
QToolButton#kali-strip-btn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 4px;
}}
QToolButton#kali-strip-btn:hover {{
    background: {card_hover};
    border: 1px solid {card_border};
}}
QToolButton#kali-strip-btn:pressed {{
    background: {accent_18};
    border-color: {accent_35};
}}
QLabel#chatHeaderTitle {{
    color: {text};
    font-size: 10pt;
    font-weight: 600;
}}
QLabel#chatHeaderMode {{
    background: {header_mode_bg};
    border: 1px solid {card_border};
    border-radius: 9px;
    color: {muted};
    font-size: 7.25pt;
    font-weight: 600;
    padding: 1px 8px;
}}
QLabel#chatHeaderDot {{
    background: qradialgradient(cx:0.38, cy:0.32, radius:0.85, fx:0.32, fy:0.28,
        stop:0 rgba(255, 255, 255, 0.65), stop:0.42 {dot_off}, stop:1 {dot_off});
    border: none;
    border-radius: 4px;
}}
QLabel#chatHeaderDot[state="busy"] {{
    background: qradialgradient(cx:0.38, cy:0.32, radius:0.85, fx:0.32, fy:0.28,
        stop:0 rgba(255, 255, 255, 0.95), stop:0.34 {accent}, stop:1 {accent});
    border: 2px solid {dot_glow};
}}
QLabel#kali-strip-label {{
    color: {muted};
    font-size: 7.5pt;
}}

QWidget#kali-chat-canvas {{
    background: transparent;
}}
QWidget#chatMinimap {{
    background: transparent;
    border: none;
}}

QScrollArea#kali-well-3d QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 4px 2px;
}}
QScrollArea#kali-well-3d QScrollBar::handle:vertical {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {scroll_handle}, stop:0.5 {scroll_mid}, stop:1 {scroll_handle});
    border: 1px solid {scroll_border};
    border-top-color: {scroll_specular};
    border-radius: 4px;
    min-height: 32px;
    margin: 1px;
}}
QScrollArea#kali-well-3d QScrollBar::handle:vertical:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {scroll_hover}, stop:0.5 {scroll_hover_mid}, stop:1 {scroll_hover});
    border-color: {accent_35};
    border-top-color: {scroll_specular};
}}
QScrollArea#kali-well-3d QScrollBar::handle:vertical:pressed {{
    background: {scroll_hover_mid};
    border-color: {accent_soft};
}}
QScrollArea#kali-well-3d QScrollBar::add-line:vertical,
QScrollArea#kali-well-3d QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollArea#kali-well-3d QScrollBar::add-page:vertical,
QScrollArea#kali-well-3d QScrollBar::sub-page:vertical {{
    background: transparent;
}}

QFrame#kali-message-bubble-3d[kind="user"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {user_a}, stop:1 {user_b});
    border: 1px solid {user_border};
    border-radius: 16px;
    border-bottom-right-radius: 5px;
}}
QFrame#kali-message-bubble-3d[kind="assistant"] {{
    border: 1px solid transparent;
    border-radius: 12px;
}}
QFrame#kali-message-bubble-3d[kind="assistant"]:hover {{
    background: {assistant_hover};
}}
QFrame#kali-message-bubble-3d[kind="tool"] {{
    background: {card_bg};
    border: 1px solid {card_border};
    border-radius: 12px;
}}
QFrame#kali-message-bubble-3d[kind="tool"]:hover {{
    border-color: {accent_35};
    background: {card_hover};
}}
QLabel#msgAvatar {{
    border-radius: 10px;
}}
QLabel#chatEyebrow {{
    color: {text};
    font-size: 8pt;
    font-weight: 600;
}}
QLabel#chatTime, QLabel#chatHeaderBadge {{
    color: {muted};
    font-size: 7.25pt;
}}
QLabel#chatUserTime {{
    color: {muted};
    font-size: 7pt;
}}
QLabel#kali-message-body, QLabel#messageBody {{
    color: {text};
    font-size: 10.25pt;
}}

QFrame#kali-tool-card-3d {{
    background: {card_bg};
    border: 1px solid {card_border};
    border-radius: 12px;
}}
QFrame#kali-tool-card-3d:hover {{
    background: {card_hover};
    border: 1px solid {accent_35};
}}
QLabel#chatToolTitle {{
    color: {text};
    font-size: 8.5pt;
    font-weight: 600;
}}
QFrame#kali-code-block-3d {{
    background: {card_bg};
    border: 1px solid {card_border};
    border-radius: 12px;
}}
QFrame#kali-code-block-titlebar {{
    border-bottom: 1px solid {card_border};
}}
QLabel#kali-code-block-title {{
    color: {muted};
    font-size: 7.5pt;
    font-weight: 600;
}}

QFrame#toolActivityGroup {{
    background: transparent;
    border: none;
}}
QToolButton#toolActivityHeader {{
    background: transparent;
    border: none;
    color: {muted};
    font-size: 7.5pt;
    font-weight: 600;
    padding: 2px 4px;
}}
QToolButton#toolActivityHeader:hover {{
    color: {text};
}}

QFrame#chatComposer {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {composer_top}, stop:1 {composer_bottom});
    border: 1px solid {composer_edge};
    border-top-color: {composer_specular};
    border-radius: 18px;
}}
QFrame#chatComposer[focused="true"] {{
    border: 1px solid {accent_55};
    border-top-color: {accent_soft};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {composer_top}, stop:1 {composer_bottom});
}}
QPlainTextEdit#kali-input-3d {{
    background: transparent;
    border: none;
    color: {text};
    font-size: 10.25pt;
}}
QPushButton#kali-btn-send {{
    border-radius: 12px;
}}
QPushButton#kali-btn-send:hover {{
    background: {accent};
    border: 1px solid {accent_55};
}}
QLabel#composerHint {{
    color: {muted};
    font-size: 7.25pt;
}}
QFrame#kali-selector-row {{
    background: transparent;
}}
QLabel#chatFooterPill {{
    background: transparent;
    border: none;
}}
QWidget#chatWorkspaceFooter {{
    border-top: 1px solid {card_border};
}}
QToolButton#kali-pill-btn, QComboBox#kali-pill-combo {{
    border-radius: 10px;
}}
QToolButton#kali-pill-btn:hover, QComboBox#kali-pill-combo:hover {{
    border: 1px solid {accent_35};
}}

QPushButton#jumpLatestBtn {{
    background: {card_bg};
    border: 1px solid {accent_35};
    border-radius: 16px;
    color: {accent_soft};
    font-size: 8pt;
    font-weight: 600;
    padding: 6px 14px;
}}
QPushButton#jumpLatestBtn:hover {{
    background: {card_hover};
    border-color: {accent_55};
}}

QFrame#kali-empty-card {{
    background: transparent;
    border: none;
}}
QLabel#kali-text-hero {{
    color: {text};
    font-size: 17pt;
    font-weight: 700;
}}
QFrame#starterCard {{
    background: {card_bg};
    border: 1px solid {card_border};
    border-radius: 14px;
}}
QFrame#starterCard:hover {{
    background: {card_hover};
    border: 1px solid {accent_35};
}}

QFrame#chatFindBar {{
    background: {accent_08};
    border: 1px solid {accent_18};
    border-radius: 12px;
}}
QToolButton#chatFindButton {{
    border-radius: 8px;
    color: {accent_soft};
    font-size: 8pt;
    font-weight: 600;
    padding: 4px 9px;
}}
QToolButton#chatFindButton:hover {{
    background: {accent_18};
    border: 1px solid {accent_35};
    color: {text};
}}
QToolButton#chatFindButton:disabled {{
    color: {muted};
    background: transparent;
    border: 1px solid transparent;
}}
QLabel#chatFindCount {{
    color: {muted};
    font-size: 8pt;
    font-weight: 600;
}}
QCheckBox#messageSelectCheck::indicator,
QCheckBox#sessionSelectCheck::indicator,
QCheckBox#sessionGroupCheck::indicator {{
    width: 14px;
    height: 14px;
    border-radius: 4px;
    border: 1px solid {card_border};
    background: transparent;
}}
QCheckBox#messageSelectCheck::indicator:checked,
QCheckBox#sessionSelectCheck::indicator:checked,
QCheckBox#sessionGroupCheck::indicator:checked {{
    background: {accent};
    border: 1px solid {accent_55};
}}
"""
