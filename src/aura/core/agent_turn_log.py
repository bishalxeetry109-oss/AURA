"""Rolling JSONL log of local-model turn timings captured by the gateway."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

DEFAULT_MAX_RECORDS = 500


def format_turn_summary(record: dict[str, Any]) -> str:
    """One-line human summary of one gateway turn record."""
    prompt = int(record.get("prompt_tokens") or 0)
    cached = int(record.get("cached_tokens") or 0)
    completion = int(record.get("completion_tokens") or 0)
    decode = float(record.get("decode_tokens_per_s") or 0.0)
    ttft = float(record.get("ttft_s") or 0.0)
    parts = [f"{prompt / 1000:.1f}k prompt"]
    if cached:
        parts.append(f"{cached / 1000:.1f}k cached")
    if completion:
        parts.append(f"{completion} tok")
    if decode:
        parts.append(f"{decode:.0f} tok/s")
    rounds = int(record.get("round") or 0)
    if rounds > 1:
        parts.append(f"{rounds} rounds")
    tool_tokens = int(record.get("tool_result_tokens_est") or 0)
    if tool_tokens:
        parts.append(f"{tool_tokens / 1000:.1f}k tool")
    parts.append(f"ttft {ttft:.1f}s")
    return " · ".join(parts)


def append_turn_records(
    path: Path,
    records: Iterable[dict[str, Any]],
    *,
    max_records: int = DEFAULT_MAX_RECORDS,
) -> int:
    """Append turn records, trimming the file to the newest ``max_records``."""
    rows = [
        json.dumps(dict(record), ensure_ascii=False)
        for record in records
        if isinstance(record, dict)
    ]
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: list[str] = []
    if path.exists():
        try:
            existing = [
                line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
            ]
        except OSError:
            existing = []
    trim = max(1, int(max_records))
    combined = (existing + rows)[-trim:]
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(combined) + "\n", encoding="utf-8")
    tmp.replace(path)
    return len(rows)
