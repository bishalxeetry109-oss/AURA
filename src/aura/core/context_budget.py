"""Context-window budget accounting for the chat composer."""
from __future__ import annotations

from dataclasses import dataclass

DEFAULT_NUM_CTX = 32768
WARN_PCT = 65
CRIT_PCT = 85

_OK = "ok"
_WARN = "warn"
_CRIT = "crit"


def estimate_tokens(text: str) -> int:
    """Rough token estimate: one token per 4 characters, rounded up."""
    if not text:
        return 0
    return (len(text) + 3) // 4


def budget_level(pct: int) -> str:
    """Colour tier for a budget percentage: ``ok``, ``warn`` or ``crit``."""
    if pct >= CRIT_PCT:
        return _CRIT
    if pct >= WARN_PCT:
        return _WARN
    return _OK


@dataclass(frozen=True)
class ContextBudget:
    """Token budget for the next prompt against the context window."""

    attachment_tokens: int
    history_tokens: int
    draft_tokens: int
    num_ctx: int

    @property
    def total_tokens(self) -> int:
        return self.attachment_tokens + self.history_tokens + self.draft_tokens

    @property
    def pct(self) -> int:
        return min(100, round(self.total_tokens / max(1, self.num_ctx) * 100))

    @property
    def level(self) -> str:
        return budget_level(self.pct)


def budget_summary(
    attachments: list[str] | None = None,
    history: list[str] | None = None,
    draft: str = "",
    num_ctx: int = DEFAULT_NUM_CTX,
) -> ContextBudget:
    """Sum token estimates for attachments, chat history and the draft prompt."""
    return ContextBudget(
        attachment_tokens=sum(estimate_tokens(a) for a in (attachments or [])),
        history_tokens=sum(estimate_tokens(h) for h in (history or [])),
        draft_tokens=estimate_tokens(draft),
        num_ctx=max(1, num_ctx),
    )
