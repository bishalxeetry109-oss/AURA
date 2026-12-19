"""Bounded tool-output truncation for model prompts.

Keeps the head and tail of long logs (failures live at the tail) plus any
line that looks like an error, so a 5-step agent loop never re-reads a
multi-thousand-line pytest dump on every turn.
"""
from __future__ import annotations

import re

MAX_TOOL_LINES = 250
MAX_TOOL_CHARS = 16_000

_ERROR_RE = re.compile(r"\b(FAILED|ERROR|Traceback|AssertionError|SyntaxError|panic:|error:|exception)\b", re.I)


def truncate_output(
    text: str,
    *,
    max_lines: int = MAX_TOOL_LINES,
    max_chars: int = MAX_TOOL_CHARS,
) -> str:
    """Truncate long output to head+tail with an explicit marker line."""
    if not text:
        return ""
    lines = text.splitlines()
    if len(lines) <= max_lines and len(text) <= max_chars:
        return text
    head_count = max(1, max_lines // 3)
    tail_count = max(1, max_lines - head_count - 1)
    head = lines[:head_count]
    tail = lines[-tail_count:] if tail_count else []
    omitted = len(lines) - len(head) - len(tail)
    kept_error_lines = [
        line for line in lines[head_count : len(lines) - tail_count] if _ERROR_RE.search(line)
    ][:20]
    parts = list(head)
    if kept_error_lines:
        parts.append("... [error lines from truncated middle]")
        parts.extend(kept_error_lines)
    parts.append(f"... [truncated {omitted} lines] ...")
    parts.extend(tail)
    result = "\n".join(parts)
    if len(result) > max_chars:
        result = result[:max_chars].rstrip() + "\n... [truncated]"
    return result


def truncate_chars(text: str, max_chars: int = MAX_TOOL_CHARS) -> str:
    """Char cap with a short tail suffix; fast path for already-small text."""
    if len(text) <= max_chars:
        return text
    cut = max(0, max_chars - 24)
    return text[:cut].rstrip() + "\n... [truncated]"
