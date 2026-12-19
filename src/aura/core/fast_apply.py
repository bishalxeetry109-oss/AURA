"""SEARCH/REPLACE fast-apply engine with fuzzy line matching.

Local models are far faster at emitting a small targeted patch than
regenerating a whole file. The block format is::

    <<<<<<< SEARCH
    old lines
    =======
    new lines
    >>>>>>> REPLACE

Matching strategy (cheapest first, all in-memory, no disk I/O):

1. exact substring match;
2. line-normalized match (trailing whitespace / blank-line drift ignored);
3. fuzzy match: ``difflib.SequenceMatcher`` over a sliding window of lines,
   accepting the best window whose ratio clears ``min_ratio`` so slight
   misindentation no longer forces a failed edit + retry round-trip.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

SEARCH_MARKER = "<<<<<<< SEARCH"
REPLACE_MARKER = ">>>>>>> REPLACE"
SEPARATOR = "======="

_BLOCK_RE = re.compile(
    r"^<<<<<<< SEARCH[^\n]*\n(.*?)^=======[^\n]*\n(.*?)^>>>>>>> REPLACE[^\n]*$",
    re.DOTALL | re.MULTILINE,
)

DEFAULT_MIN_RATIO = 0.85


@dataclass(frozen=True)
class SearchReplaceBlock:
    search: str
    replace: str


@dataclass(frozen=True)
class ApplyResult:
    ok: bool
    content: str
    applied: int
    error: str = ""
    match_kind: str = ""


def parse_search_replace_blocks(text: str) -> list[SearchReplaceBlock]:
    """Extract every SEARCH/REPLACE block from model output, in order."""
    if not text:
        return []
    blocks: list[SearchReplaceBlock] = []
    for match in _BLOCK_RE.finditer(text):
        search = match.group(1)
        replace = match.group(2)
        if search.endswith("\n"):
            search = search[:-1]
        if replace.endswith("\n"):
            replace = replace[:-1]
        blocks.append(SearchReplaceBlock(search=search, replace=replace))
    return blocks


def _normalize_lines(text: str) -> list[str]:
    return [line.rstrip() for line in text.splitlines()]


def _line_offsets(text: str) -> list[int]:
    offsets: list[int] = []
    pos = 0
    for line in text.splitlines(keepends=True):
        offsets.append(pos)
        pos += len(line)
    offsets.append(len(text))
    return offsets


def _span_end(haystack: str, offsets: list[int], start: int, count: int) -> int:
    end = offsets[start + count]
    segment = haystack[offsets[start + count - 1] : end]
    if segment.endswith("\r\n"):
        end -= 2
    elif segment.endswith("\n"):
        end -= 1
    return end


def _find_normalized(haystack: str, needle: str) -> tuple[int, int] | None:
    """Line-window match ignoring trailing whitespace. Returns char span."""
    hay = _normalize_lines(haystack)
    ndl = _normalize_lines(needle)
    if not ndl or len(ndl) > len(hay):
        return None
    hay_stripped = [line.strip() for line in hay]
    ndl_stripped = [line.strip() for line in ndl]
    offsets = _line_offsets(haystack)
    for start in range(len(hay) - len(ndl) + 1):
        window = hay_stripped[start : start + len(ndl)]
        if window == ndl_stripped:
            return offsets[start], _span_end(haystack, offsets, start, len(ndl))
    return None


def _squash(text: str) -> str:
    return "".join(text.split())


def _find_fuzzy(haystack: str, needle: str, min_ratio: float) -> tuple[int, int] | None:
    hay = _normalize_lines(haystack)
    ndl = _normalize_lines(needle)
    if not ndl or len(ndl) > len(hay):
        return None
    hay_stripped = [line.strip() for line in hay]
    needle_key = _squash("\n".join(ndl))
    if not needle_key:
        return None
    offsets = _line_offsets(haystack)
    best_ratio = 0.0
    best_span: tuple[int, int] | None = None
    sizes = sorted({max(1, len(ndl) - 1), len(ndl), min(len(hay), len(ndl) + 1)})
    for size in sizes:
        for start in range(len(hay) - size + 1):
            window_key = _squash("\n".join(hay_stripped[start : start + size]))
            ratio = difflib.SequenceMatcher(None, needle_key, window_key).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_span = (offsets[start], _span_end(haystack, offsets, start, size))
                if best_ratio >= 0.99:
                    break
        if best_ratio >= 0.99:
            break
    if best_span is not None and best_ratio >= min_ratio:
        return best_span
    return None


def apply_block(content: str, block: SearchReplaceBlock, *, min_ratio: float = DEFAULT_MIN_RATIO) -> ApplyResult:
    """Apply one SEARCH/REPLACE block to ``content`` (pure, no I/O)."""
    if not block.search:
        return ApplyResult(ok=False, content=content, applied=0, error="empty SEARCH block")
    idx = content.find(block.search)
    if idx != -1:
        end = idx + len(block.search)
        return ApplyResult(
            ok=True,
            content=content[:idx] + block.replace + content[end:],
            applied=1,
            match_kind="exact",
        )
    span = _find_normalized(content, block.search)
    if span is not None:
        start, end = span
        return ApplyResult(
            ok=True,
            content=content[:start] + block.replace + content[end:],
            applied=1,
            match_kind="normalized",
        )
    span = _find_fuzzy(content, block.search, min_ratio)
    if span is not None:
        start, end = span
        return ApplyResult(
            ok=True,
            content=content[:start] + block.replace + content[end:],
            applied=1,
            match_kind="fuzzy",
        )
    return ApplyResult(
        ok=False,
        content=content,
        applied=0,
        error=f"SEARCH block not found ({len(block.search.splitlines())} lines, fuzzy < {min_ratio})",
    )


def apply_search_replace(
    content: str,
    text: str,
    *,
    min_ratio: float = DEFAULT_MIN_RATIO,
) -> ApplyResult:
    """Parse and apply every block in ``text`` to ``content`` sequentially.

    Stops at the first failing block and returns the content with the
    blocks applied so far, so callers can show exactly what would change.
    """
    blocks = parse_search_replace_blocks(text)
    if not blocks:
        return ApplyResult(ok=False, content=content, applied=0, error="no SEARCH/REPLACE blocks found")
    current = content
    applied = 0
    last_kind = ""
    for block in blocks:
        result = apply_block(current, block, min_ratio=min_ratio)
        if not result.ok:
            return ApplyResult(ok=False, content=current, applied=applied, error=result.error)
        current = result.content
        applied += 1
        last_kind = result.match_kind
    return ApplyResult(ok=True, content=current, applied=applied, match_kind=last_kind)
