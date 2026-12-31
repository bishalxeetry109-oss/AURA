"""Tests for the context-window budget accounting."""
from __future__ import annotations

from aura.core.context_budget import (
    DEFAULT_NUM_CTX,
    budget_level,
    budget_summary,
    estimate_tokens,
)


class TestTokenEstimates:
    def test_estimate_tokens_rounds_up_to_ceil_chars_over_4(self) -> None:
        assert estimate_tokens("") == 0
        assert estimate_tokens("abcd") == 1
        assert estimate_tokens("abcde") == 2
        assert estimate_tokens("a" * 401) == 101

    def test_budget_level_thresholds_match_web(self) -> None:
        assert budget_level(0) == "ok"
        assert budget_level(64) == "ok"
        assert budget_level(65) == "warn"
        assert budget_level(84) == "warn"
        assert budget_level(85) == "crit"
        assert budget_level(100) == "crit"


class TestBudgetSummary:
    def test_summary_sums_attachments_history_and_draft(self) -> None:
        budget = budget_summary(
            attachments=["a" * 400],  # 100 tokens
            history=["b" * 200, "c" * 100],  # 50 + 25
            draft="d" * 8,  # 2 tokens
            num_ctx=DEFAULT_NUM_CTX,
        )
        assert budget.attachment_tokens == 100
        assert budget.history_tokens == 75
        assert budget.draft_tokens == 2
        assert budget.total_tokens == 177
        assert budget.pct == 1
        assert budget.level == "ok"

    def test_summary_warns_and_crits_at_thresholds(self) -> None:
        warn = budget_summary(attachments=["x" * (DEFAULT_NUM_CTX * 3)], num_ctx=DEFAULT_NUM_CTX)
        # 3 * 32768 / 4 = 24576 tokens = 75% -> warn
        assert warn.pct == 75
        assert warn.level == "warn"

        crit = budget_summary(attachments=["x" * (DEFAULT_NUM_CTX * 4)], num_ctx=DEFAULT_NUM_CTX)
        # 4 * 32768 / 4 = 32768 tokens = 100% -> crit (capped)
        assert crit.pct == 100
        assert crit.level == "crit"

    def test_summary_never_divides_by_zero(self) -> None:
        budget = budget_summary(draft="hi", num_ctx=0)
        assert budget.num_ctx == 1
        assert budget.pct == 100
