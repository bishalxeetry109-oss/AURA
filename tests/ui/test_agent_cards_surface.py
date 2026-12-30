"""Agent dock cards are themed by QSS, not by inline stylesheets."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import build_qss

_WIDGETS = Path(__file__).resolve().parents[2] / "src" / "aura" / "ui" / "widgets"
_CARDS = (
    "implementationPlanCard",
    "planRetryFailureCard",
    "changeSetCard",
    "changeSetProposalFailureCard",
)


def test_agent_cards_layer_ships_last_and_balanced() -> None:
    for theme in sorted(PALETTES):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        assert "Agent dock cards" in qss
        for name in _CARDS:
            assert f"QFrame#{name}" in qss, name
        assert qss.index("Agent dock cards") > qss.index("Settings pages")


def test_primary_actions_use_the_accent_fill() -> None:
    qss = build_qss("dark")
    for name in (
        "acceptImplementationPlanButton",
        "openChangeSetReviewButton",
    ):
        assert f"QPushButton#{name}" in qss, name


def test_cards_no_longer_carry_inline_stylesheets() -> None:
    for module in ("chat_panel_plans.py", "chat_panel_changesets.py", "chat_panel_proposals.py"):
        source = (_WIDGETS / module).read_text(encoding="utf-8")
        assert "card.setStyleSheet" not in source, module
