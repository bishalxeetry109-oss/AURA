"""Agent dock cards — plans, change sets, coordination and recovery notices.

The chat panel splits its structured cards across several mixins; this layer
gives all of them the same quiet glass card the session-recovery group already
uses: a glass frame with a 12 px radius, a strong title, muted body copy, a
flowing row of ghost buttons and one accent call to action.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.palettes import LIGHT_THEMES

_CARDS = (
    "implementationPlanCard",
    "planRetryFailureCard",
    "changeSetCard",
    "changeSetProposalFailureCard",
    "workspaceCoordinationCard",
)


def agent_cards_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    text = t["text"]
    muted = t["text_muted"]
    mono = t.get("mono_stack") or '"JetBrains Mono", "Cascadia Code", Consolas, monospace'

    if light:
        glass_bg = "rgba(255, 255, 255, 0.74)"
        glass_border = "rgba(23, 24, 28, 0.10)"
        glass_hover = "rgba(255, 255, 255, 0.96)"
        accent_fg = "#ffffff"
    else:
        glass_bg = "rgba(255, 255, 255, 0.03)"
        glass_border = "rgba(255, 255, 255, 0.075)"
        glass_hover = "rgba(255, 255, 255, 0.07)"
        accent_fg = "#061018" if theme == "cyber" else "#ffffff"

    accent_35 = _rgba(accent, 0.35)
    accent_18 = _rgba(accent, 0.18)

    card_selectors = ",\n".join(f"QFrame#{name}" for name in _CARDS)
    label_selectors = ",\n".join(f"QFrame#{name} QLabel" for name in _CARDS)
    title_selectors = ",\n".join(f"QFrame#{name} QLabel:first-child" for name in _CARDS)
    button_selectors = ",\n".join(f"QFrame#{name} QPushButton" for name in _CARDS)
    button_hover = ",\n".join(f"QFrame#{name} QPushButton:hover" for name in _CARDS)
    button_pressed = ",\n".join(f"QFrame#{name} QPushButton:pressed" for name in _CARDS)
    button_disabled = ",\n".join(f"QFrame#{name} QPushButton:disabled" for name in _CARDS)

    return f"""
/* ======================================================
   Agent dock cards — plan, change set, coordination notices
   ====================================================== */

{card_selectors} {{
    background: {glass_bg};
    border: 1px solid {glass_border};
    border-radius: 12px;
}}

{label_selectors} {{
    color: {muted};
    font-size: 8.5pt;
    background: transparent;
}}

{title_selectors} {{
    color: {text};
    font-size: 9.5pt;
    font-weight: 600;
}}

QLabel#changeSetScopeLabel,
QLabel#changeSetChatStatus,
QLabel#workspaceCoordinationDetails {{
    font-family: {mono};
    font-size: 8.25pt;
}}

{button_selectors} {{
    background: {glass_bg};
    color: {text};
    border: 1px solid {glass_border};
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 8.5pt;
    font-weight: 500;
}}

{button_hover} {{
    background: {glass_hover};
    border-color: {accent_35};
}}

{button_pressed} {{
    background: {accent_18};
    border-color: {accent};
}}

{button_disabled} {{
    color: {muted};
    border-color: {glass_border};
}}

QFrame#implementationPlanCard QPushButton#acceptImplementationPlanButton,
QFrame#changeSetCard QPushButton#openChangeSetReviewButton,
QFrame#workspaceCoordinationCard QPushButton#retryCoordinationArbitrationButton,
QFrame#implementationPlanCard QPushButton#generateImplementationPlanProposalButton {{
    background: {accent_soft};
    color: {accent_fg};
    border: 1px solid {accent_soft};
    font-weight: 600;
}}

QFrame#implementationPlanCard QPushButton#acceptImplementationPlanButton:hover,
QFrame#changeSetCard QPushButton#openChangeSetReviewButton:hover,
QFrame#workspaceCoordinationCard QPushButton#retryCoordinationArbitrationButton:hover,
QFrame#implementationPlanCard QPushButton#generateImplementationPlanProposalButton:hover {{
    background: {accent};
    border-color: {accent};
}}
"""
