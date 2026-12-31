"""Pure helpers for the Cursor-style editor AI API.

Edits use one-based line/column coordinates, matching the editor UI and the
LSP bridge conversions. Both flat keys (``startLine``/``start_column``) and
nested ``range`` dictionaries are accepted.
"""
from __future__ import annotations

import difflib
from typing import Any


def normalize_edit(edit: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(edit, dict):
        raise ValueError("Each edit must be a dictionary")
    rng = edit.get("range") if isinstance(edit.get("range"), dict) else {}

    def _num(*values: Any, default: int) -> int:
        for value in values:
            if value is None:
                continue
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
        return default

    start_line = _num(
        edit.get("startLine"),
        edit.get("start_line"),
        rng.get("startLineNumber"),
        rng.get("startLine"),
        default=1,
    )
    start_col = _num(
        edit.get("startColumn"),
        edit.get("start_column"),
        rng.get("startColumn"),
        rng.get("start_column"),
        default=1,
    )
    end_line = _num(
        edit.get("endLine"),
        edit.get("end_line"),
        rng.get("endLineNumber"),
        rng.get("endLine"),
        default=start_line,
    )
    end_col = _num(
        edit.get("endColumn"),
        edit.get("end_column"),
        rng.get("endColumn"),
        rng.get("end_column"),
        default=start_col,
    )
    if isinstance(rng.get("start"), dict):
        start = rng["start"]
        start_line = _num(start.get("line"), default=start_line - 1) + 1
        start_col = _num(start.get("character"), default=start_col - 1) + 1
    if isinstance(rng.get("end"), dict):
        end = rng["end"]
        end_line = _num(end.get("line"), default=end_line - 1) + 1
        end_col = _num(end.get("character"), default=end_col - 1) + 1
    start_line = max(1, start_line)
    start_col = max(1, start_col)
    end_line = max(start_line, end_line)
    end_col = max(1, end_col)
    return {
        "startLine": start_line,
        "startColumn": start_col,
        "endLine": end_line,
        "endColumn": end_col,
        "text": str(edit.get("text", edit.get("newText", "")) or ""),
    }


def normalize_edits(edits: list[dict[str, Any]] | dict[str, Any] | None) -> list[dict[str, Any]]:
    if edits is None:
        return []
    if isinstance(edits, dict):
        edits = [edits]
    return [normalize_edit(edit) for edit in edits]


def _offset_for(text: str, line: int, column: int) -> int:
    lines = text.splitlines(keepends=True)
    if not lines:
        return 0
    line = max(1, min(line, len(lines) + 1))
    offset = sum(len(item) for item in lines[: line - 1])
    target = lines[line - 1] if line - 1 < len(lines) else ""
    content = target.rstrip("\r\n")
    offset += max(0, min(column - 1, len(content)))
    return min(offset, len(text))


def apply_edits_to_text(text: str, edits: list[dict[str, Any]]) -> str:
    """Apply normalized edits in reverse document order."""
    normalized = normalize_edits(edits)
    ranges = []
    for edit in normalized:
        start = _offset_for(text, edit["startLine"], edit["startColumn"])
        end = _offset_for(text, edit["endLine"], edit["endColumn"])
        ranges.append((start, end, edit["text"]))
    result = text
    for start, end, replacement in sorted(ranges, key=lambda r: (r[0], r[1]), reverse=True):
        result = result[:start] + replacement + result[end:]
    return result


def surrounding_context(
    text: str,
    line: int,
    column: int = 1,
    *,
    before: int = 10,
    after: int = 10,
) -> dict[str, Any]:
    lines = text.splitlines()
    total = len(lines)
    if total == 0:
        return {"text": "", "startLine": 1, "endLine": 0, "line": 1, "column": 1}
    line = max(1, min(int(line or 1), total))
    start = max(1, line - max(0, int(before)))
    end = min(total, line + max(0, int(after)))
    return {
        "text": "\n".join(lines[start - 1 : end]),
        "startLine": start,
        "endLine": end,
        "line": line,
        "column": max(1, int(column or 1)),
    }


def unified_diff_for_edits(text: str, edits: list[dict[str, Any]], path: str = "") -> str:
    new_text = apply_edits_to_text(text, edits)
    old_lines = text.splitlines()
    new_lines = new_text.splitlines()
    return "\n".join(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=path or "current",
            tofile="AI edit",
            lineterm="",
        )
    )
