"""Prefix-cache-friendly prompt layout and rolling history compaction.

Ollama (llama.cpp) reuses the KV cache for an unchanged prompt prefix, so
everything that is identical across turns (system rules, repo map, project
facts) must come first in a byte-stable order, and everything that changes
per turn (timestamps, user text, attachments, tool results) goes last.
Reordering or injecting volatile data at the top invalidates the whole
cache and re-evaluates the full prompt on every turn.
"""
from __future__ import annotations

from dataclasses import dataclass

from aura.core.context_budget import estimate_tokens
from aura.core.output_truncate import truncate_output

_COMPACT_NOTE = "[earlier context compacted to save tokens]"


def stable_block(label: str, body: str) -> str:
    """Format one labelled block. Label order is the caller's sort key."""
    return f"[{label}]\n{body.strip()}"


def clip_block(body: str, max_chars: int) -> str:
    """Trim a context block to a byte budget so one block can't crowd prefill."""
    text = str(body or "").strip()
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    marker = "\n… [truncated]"
    keep = max(0, max_chars - len(marker))
    return text[:keep].rstrip() + marker


def assemble_prompt(
    static_blocks: list[tuple[str, str]],
    dynamic_blocks: list[tuple[str, str]],
    *,
    user_text: str = "",
) -> str:
    """Static blocks (sorted by label) first, dynamic blocks last, user text final.

    Sorting static blocks by label guarantees byte-identical prefixes across
    turns regardless of the order callers collected them in.
    """
    static = [stable_block(label, body) for label, body in sorted(static_blocks, key=lambda kv: kv[0]) if body.strip()]
    dynamic = [stable_block(label, body) for label, body in dynamic_blocks if body.strip()]
    parts = static + dynamic
    if user_text.strip():
        parts.append(user_text.strip())
    return "\n\n".join(parts)


@dataclass(frozen=True)
class CompactedMessage:
    role: str
    content: str


def compact_history(
    messages: list[CompactedMessage],
    *,
    max_tokens: int = 12_000,
    keep_recent: int = 6,
) -> list[CompactedMessage]:
    """Rolling compaction: stub out old bulky tool results once over budget.

    Keeps the most recent ``keep_recent`` messages intact and replaces the
    content of older tool/assistant messages with a short stub so the active
    context stays small and fast without losing the task structure.
    """
    if not messages:
        return []
    total = sum(estimate_tokens(m.content) for m in messages)
    if total <= max_tokens:
        return list(messages)
    cutoff = max(0, len(messages) - keep_recent)
    out: list[CompactedMessage] = []
    noted = False
    for idx, msg in enumerate(messages):
        if idx < cutoff and msg.role in {"tool", "assistant"} and len(msg.content) > 400:
            stub = truncate_output(msg.content, max_lines=20, max_chars=800)
            if not noted:
                stub = _COMPACT_NOTE + "\n" + stub
                noted = True
            out.append(CompactedMessage(role=msg.role, content=stub))
        else:
            out.append(msg)
    return out


def dynamic_num_ctx(estimated_tokens: int, tiers: tuple[int, ...] = (4096, 8192, 16384, 32768)) -> int:
    """Smallest tier that comfortably fits the estimate (2x headroom).

    Quick chats start at 4096 instead of paying full 32k prefill; agent
    loops scale up only when the prompt actually needs it.
    """
    need = max(1, int(estimated_tokens)) * 2
    for tier in tiers:
        if tier >= need:
            return tier
    return tiers[-1]
