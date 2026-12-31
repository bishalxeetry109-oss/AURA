from __future__ import annotations

import json
from pathlib import Path

from aura.core.agent_turn_log import append_turn_records, format_turn_summary


def test_format_turn_summary_includes_cache_and_decode() -> None:
    text = format_turn_summary(
        {
            "prompt_tokens": 3200,
            "cached_tokens": 1400,
            "completion_tokens": 42,
            "decode_tokens_per_s": 18.2,
            "ttft_s": 12.5,
        }
    )
    assert "3.2k prompt" in text
    assert "1.4k cached" in text
    assert "42 tok" in text
    assert "18 tok/s" in text
    assert "ttft 12.5s" in text


def test_append_turn_records_trims_to_max(tmp_path: Path) -> None:
    path = tmp_path / "agent-turns.jsonl"
    assert append_turn_records(path, []) == 0
    assert append_turn_records(path, [{"i": 0}, {"i": 1}, {"i": 2}], max_records=4) == 3
    appended = append_turn_records(path, [{"i": 3}, {"i": 4}], max_records=4)
    assert appended == 2
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [row["i"] for row in rows] == [1, 2, 3, 4]


def test_format_turn_summary_includes_rounds_and_tool_tokens() -> None:
    text = format_turn_summary(
        {
            "prompt_tokens": 3200,
            "completion_tokens": 42,
            "ttft_s": 12.5,
            "round": 3,
            "tool_result_tokens_est": 1200,
        }
    )
    assert "3 rounds" in text
    assert "1.2k tool" in text
