"""Tests for the context-window budget and workspace index stats."""
from __future__ import annotations

from pathlib import Path

from aura.core.context_budget import (
    DEFAULT_NUM_CTX,
    budget_level,
    budget_summary,
    estimate_tokens,
    format_bytes,
    workspace_index_stats,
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


class TestFormatBytes:
    def test_format_bytes_matches_web_helper(self) -> None:
        assert format_bytes(0) == "0 B"
        assert format_bytes(512) == "512 B"
        assert format_bytes(2048) == "2.0 KB"
        assert format_bytes(5 * 1024 * 1024) == "5.0 MB"


class TestWorkspaceIndex:
    def test_stats_for_empty_root(self) -> None:
        empty = workspace_index_stats(None)
        assert empty.file_count == 0
        assert workspace_index_stats(Path("Z:/definitely/not/a/dir")).file_count == 0

    def test_stats_skip_noise_dirs_and_count_languages(self, tmp_path: Path) -> None:
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.py").write_text("print('hi')\n")
        (tmp_path / "src" / "util.py").write_text("x = 1\n")
        (tmp_path / "src" / "app.ts").write_text("const x = 1;\n")
        (tmp_path / "main.py").write_text("entry\n")
        (tmp_path / "package.json").write_text("{}\n")
        noise = tmp_path / "node_modules" / "pkg"
        noise.mkdir(parents=True)
        (noise / "index.js").write_text("noise\n")
        cache = tmp_path / "__pycache__"
        cache.mkdir()
        (cache / "main.cpython-313.pyc").write_bytes(b"noise")
        (tmp_path / ".hidden").write_text("nope\n")

        stats = workspace_index_stats(tmp_path)
        assert stats.file_count == 5
        assert stats.dir_count == 1  # node_modules filtered before counting
        counted = [
            tmp_path / "src" / "main.py",
            tmp_path / "src" / "util.py",
            tmp_path / "src" / "app.ts",
            tmp_path / "main.py",
            tmp_path / "package.json",
        ]
        assert stats.total_bytes == sum(p.stat().st_size for p in counted)
        assert not stats.truncated
        assert stats.top_languages[0] == ("Python", 3)
        assert ("TypeScript", 1) in stats.top_languages
        assert "main.py" in stats.entrypoints
        assert "package.json" in stats.entrypoints
        assert all("node_modules" not in e for e in stats.entrypoints)

    def test_truncates_at_max_files(self, tmp_path: Path) -> None:
        from aura.core.context_budget import MAX_INDEX_FILES

        for i in range(MAX_INDEX_FILES + 10):
            (tmp_path / f"f{i:05d}.txt").write_text("x")
        stats = workspace_index_stats(tmp_path)
        assert stats.file_count == MAX_INDEX_FILES
        assert stats.truncated


def test_session_digest_is_empty_for_short_sessions() -> None:
    from aura.core.context_budget import session_digest

    assert session_digest([]) == ""
    assert session_digest([("hi", "hello")] * 4) == ""


def test_session_digest_keeps_recent_turns_within_budget() -> None:
    from aura.core.context_budget import session_digest

    turns = [(f"prompt {i} " + "x" * 600, f"reply {i} " + "y" * 600) for i in range(20)]
    digest = session_digest(turns)
    assert digest
    assert len(digest) <= 1800
    assert "prompt 19" in digest
    assert "prompt 0 " not in digest
