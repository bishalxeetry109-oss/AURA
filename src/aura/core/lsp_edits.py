"""Helpers to apply LSP TextEdit/WorkspaceEdit payloads to text."""
from __future__ import annotations


def _offset_for(text: str, line: int, character: int) -> int:
    if line <= 0:
        return max(0, min(character, len(text)))
    lines = text.split("\n")
    target = min(max(0, int(line)), max(0, len(lines) - 1))
    offset = 0
    for index in range(target):
        offset += len(lines[index]) + 1
    offset += min(max(0, int(character)), len(lines[target]) if target < len(lines) else 0)
    return min(offset, len(text))


def apply_text_edits(text: str, edits: list[dict]) -> str:
    """Apply LSP TextEdits (0-based line/character ranges) to text."""
    normalized = [
        edit for edit in edits or [] if isinstance(edit, dict) and "range" in edit
    ]
    prepared: list[tuple[int, int, str]] = []
    for edit in normalized:
        rng = edit.get("range") or {}
        start = rng.get("start") or {}
        end = rng.get("end") or {}
        start_offset = _offset_for(
            text, int(start.get("line", 0) or 0), int(start.get("character", 0) or 0)
        )
        end_offset = _offset_for(
            text, int(end.get("line", 0) or 0), int(end.get("character", 0) or 0)
        )
        if end_offset < start_offset:
            start_offset, end_offset = end_offset, start_offset
        prepared.append((start_offset, end_offset, str(edit.get("newText", ""))))
    for start_offset, end_offset, new_text in sorted(
        prepared, key=lambda row: row[0], reverse=True
    ):
        text = text[:start_offset] + new_text + text[end_offset:]
    return text
