"""Speed features: stream batching, truncation, prompt layout, fast-apply, symbols."""
from __future__ import annotations

import pytest

from aura.core.output_truncate import truncate_output
from aura.core.prompt_layout import CompactedMessage, assemble_prompt, compact_history, dynamic_num_ctx
from aura.core.stream_batcher import StreamBatcher
from aura.core.symbol_index import SymbolIndex, extract_symbols


def test_stream_batcher_buffers_until_flush():
    batcher = StreamBatcher(flush_interval_ms=40, max_chars=10)
    assert batcher.append("ab", now_ms=0.0) == ""
    assert batcher.pending_chars == 2
    assert batcher.due(39.0) is False
    assert batcher.due(40.0) is True
    assert batcher.take(now_ms=40.0) == "ab"
    assert batcher.take() == ""


def test_stream_batcher_flushes_when_full():
    batcher = StreamBatcher(max_chars=4)
    assert batcher.append("ab") == ""
    assert batcher.append("cd") == "abcd"
    assert batcher.pending_chars == 0


def test_truncate_output_passthrough_and_marker():
    assert truncate_output("short\ntext") == "short\ntext"
    long_text = "\n".join(f"line {i}" for i in range(1000))
    out = truncate_output(long_text, max_lines=30, max_chars=10_000)
    assert "[truncated" in out
    assert out.startswith("line 0")
    assert out.rstrip().endswith("line 999")


def test_truncate_output_keeps_error_lines_from_middle():
    lines = [f"ok {i}" for i in range(500)]
    lines[250] = "FAILED tests/test_x.py::test_y - AssertionError"
    out = truncate_output("\n".join(lines), max_lines=30, max_chars=10_000)
    assert "FAILED" in out


def test_assemble_prompt_static_sorted_first_user_last():
    prompt = assemble_prompt(
        [("tools", "tool schemas"), ("repo", "symbols")],
        [("attachments", "file body")],
        user_text="fix the bug",
    )
    assert prompt.index("[repo]") < prompt.index("[tools]") < prompt.index("[attachments]")
    assert prompt.rstrip().endswith("fix the bug")


def test_compact_history_stubs_old_keeps_recent_same_length():
    messages = [CompactedMessage(role="tool", content="x" * 5000)]
    messages += [CompactedMessage(role="user", content=f"turn {i}") for i in range(8)]
    messages.append(CompactedMessage(role="tool", content="y" * 5000))
    out = compact_history(messages, max_tokens=100, keep_recent=2)
    assert len(out) == len(messages)
    assert "compacted" in out[0].content
    assert out[-1].content == "y" * 5000


def test_dynamic_num_ctx_tiers():
    assert dynamic_num_ctx(100) == 4096
    assert dynamic_num_ctx(3000) == 8192
    assert dynamic_num_ctx(9000) == 32768
    assert dynamic_num_ctx(100_000) == 32768


def test_extract_python_symbols_ranges():
    text = "class Foo:\n    def bar(self, x: int) -> int:\n        return x\n\ndef top(a):\n    pass\n"
    symbols = extract_symbols(text, "m.py")
    by_name = {s.qualified: s for s in symbols}
    assert by_name["Foo"].kind == "class"
    assert by_name["Foo.bar"].kind == "method"
    assert by_name["Foo.bar"].line_start == 2
    assert "def bar" in by_name["Foo.bar"].signature
    assert by_name["top"].line_end == 6


def test_extract_generic_typescript_symbols():
    text = "export class Widget {\n}\nfunction make(id) { return 1; }\n"
    symbols = extract_symbols(text, "w.ts")
    assert {s.name for s in symbols} == {"Widget", "make"}


def test_symbol_index_incremental_and_repo_map(tmp_path):
    (tmp_path / "mod.py").write_text("class Alpha:\n    def run(self):\n        pass\n", encoding="utf-8")
    index = SymbolIndex(tmp_path / "symbols.db")
    try:
        stats = index.index_project(tmp_path)
        assert stats["symbols"] == 2
        assert stats["changed"] == 1
        again = index.index_project(tmp_path)
        assert again["changed"] == 0
        found = index.search(tmp_path, "Alpha")
        assert found and found[0].qualified == "Alpha"
        repo_map = index.repo_map(tmp_path, "run")
        assert "mod.py:2-3" in repo_map
        assert "Alpha.run" in repo_map
        assert "mod.py:1-3" in index.repo_map(tmp_path, "Alpha")
    finally:
        index.close()


def test_merkle_diff_detects_edit_and_delete(tmp_path):
    (tmp_path / "a.py").write_text("class A:\n    def f(self): pass\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def g(): pass\n", encoding="utf-8")
    index = SymbolIndex(tmp_path / "symbols.db")
    try:
        index.index_project(tmp_path)
        assert index.merkle_diff(tmp_path) == {"changed": [], "deleted": []}

        (tmp_path / "a.py").write_text(
            "class A:\n    def f(self):\n        return 1\n\ndef h(): pass\n", encoding="utf-8"
        )
        (tmp_path / "b.py").unlink()
        diff = index.merkle_diff(tmp_path)
        assert diff["changed"] == ["a.py"]
        assert diff["deleted"] == ["b.py"]

        stats = index.index_merkle(tmp_path)
        assert stats == {"changed": 1, "deleted": 1}
        assert index.symbols_for_file(tmp_path, "b.py") == []
        assert [s.qualified for s in index.search(tmp_path, "h")] == ["h"]
        assert index.merkle_diff(tmp_path) == {"changed": [], "deleted": []}
    finally:
        index.close()


def test_virtual_file_overlay_ram_staging_and_commit(tmp_path):
    from aura.core.virtual_file_overlay import VirtualFileOverlay

    # byte-level fixtures so assertions are newline/CRLF-safe
    (tmp_path / "a.txt").write_bytes(b"original\n")
    ov = VirtualFileOverlay(tmp_path)

    # Stage in RAM: disk untouched, read-through shows staged content.
    ov.stage_text("a.txt", "RAM edit\n")
    assert ov.read_text("a.txt") == "RAM edit\n"
    assert (tmp_path / "a.txt").read_bytes() == b"original\n"

    # Discard reverts to disk (never modified).
    assert ov.discard("a.txt") is True
    assert ov.read_text("a.txt") == "original\n"

    # Flush commits and removes the entry (disk authoritative).
    ov.stage_text("a.txt", "flushed\n")
    assert ov.flush("a.txt") is True
    assert (tmp_path / "a.txt").read_bytes() == b"flushed\n"
    # Re-stage captures flushed bytes as original.
    ov.stage_text("a.txt", "second\n")
    assert ov.original_bytes("a.txt") == b"flushed\n"

    # Created file: original None, flush creates on disk.
    ov.stage_text("new.txt", "brand new\n")
    assert ov.original_bytes("new.txt") is None
    assert ov.flush("new.txt") is True
    assert (tmp_path / "new.txt").read_bytes() == b"brand new\n"

    # Flushing the remaining staged files commits both.
    ov.stage_text("a.txt", "x\n")
    ov.stage_text("new.txt", "y\n")
    assert ov.flush("a.txt") is True
    assert ov.flush("new.txt") is True
    assert (tmp_path / "a.txt").read_bytes() == b"x\n"
    assert (tmp_path / "new.txt").read_bytes() == b"y\n"

def test_virtual_file_overlay_path_escape_and_missing(tmp_path):
    from aura.core.virtual_file_overlay import OverlayError, VirtualFileOverlay

    (tmp_path / "ok.txt").write_bytes(b"ok\n")
    ov = VirtualFileOverlay(tmp_path)
    with pytest.raises(OverlayError):
        ov.stage_text("../escape.txt", "x")
    with pytest.raises(OverlayError):
        ov.read_text("nope.txt")
    # Absolute-ish traversal via .. is blocked even when it resolves inside? no: outside blocked.
    assert ov.read_text("ok.txt") == "ok\n"  # overlay is byte-faithful (no newline translation)


def test_chat_think_defaults_off_and_explicit_on_wins():
    import asyncio

    from aura.ai.model_manager import ModelManager
    from aura.ai.providers.ollama import OllamaProvider
    from aura.core.config import AppConfig

    captured: dict = {}

    class _FakeProvider(OllamaProvider):
        async def chat(self, messages, **kwargs):
            captured.update(kwargs)
            return
            yield  # pragma: no cover

    mm = ModelManager(AppConfig())
    mm.get_provider = lambda: _FakeProvider()  # type: ignore[method-assign, assignment]

    async def _run(**kwargs) -> None:
        async for _ in mm.chat([], **kwargs):
            pass

    asyncio.run(_run())
    assert captured.get("think") is False
    asyncio.run(_run(think=True))
    assert captured.get("think") is True


def test_format_forwarded_to_ollama_provider():
    import asyncio

    from aura.ai.model_manager import ModelManager
    from aura.ai.providers.ollama import OllamaProvider
    from aura.core.config import AppConfig

    captured: dict = {}

    class _FakeProvider(OllamaProvider):
        async def chat(self, messages, **kwargs):
            captured.update(kwargs)
            return
            yield  # pragma: no cover

    mm = ModelManager(AppConfig())
    mm.get_provider = lambda: _FakeProvider()  # type: ignore[method-assign, assignment]

    async def _run() -> None:
        async for _ in mm.chat([], format={"type": "object"}):
            pass

    asyncio.run(_run())
    assert captured.get("format") == {"type": "object"}
