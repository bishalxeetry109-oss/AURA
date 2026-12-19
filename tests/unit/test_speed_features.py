"""Speed features: stream batching, truncation, prompt layout, fast-apply, symbols."""
from __future__ import annotations

import pytest

from aura.core.fast_apply import apply_search_replace, parse_search_replace_blocks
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


def test_fast_apply_exact_and_multi_block():
    src = "def f():\n    x = 1\n    return x\n"
    patch = (
        "<<<<<<< SEARCH\n    x = 1\n=======\n    x = 2\n>>>>>>> REPLACE\n"
        "<<<<<<< SEARCH\n    return x\n=======\n    return x + 1\n>>>>>>> REPLACE\n"
    )
    result = apply_search_replace(src, patch)
    assert result.ok and result.applied == 2
    assert result.content == "def f():\n    x = 2\n    return x + 1\n"


def test_fast_apply_fuzzy_indent_and_spacing_drift():
    src = "def f():\n    x = 1\n    return x\n"
    patch = "<<<<<<< SEARCH\n        x=1   \n=======\n    x = 3\n>>>>>>> REPLACE"
    result = apply_search_replace(src, patch)
    assert result.ok
    assert result.content == "def f():\n    x = 3\n    return x\n"


def test_fast_apply_no_match_reports_error():
    patch = "<<<<<<< SEARCH\n    y = 999\n=======\n    y = 0\n>>>>>>> REPLACE"
    result = apply_search_replace("x = 1\n", patch)
    assert not result.ok and result.applied == 0
    assert parse_search_replace_blocks(patch)[0].search == "    y = 999"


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


def test_warm_test_daemon_reuses_worker_and_matches_cold(tmp_path):
    import subprocess
    import sys as _sys

    from aura.core.test_daemon import TestDaemon

    test_file = tmp_path / "test_smoke.py"
    test_file.write_text(
        "def test_ok():\n    assert 1 + 1 == 2\n\n\ndef test_fail():\n    assert 1 == 2\n",
        encoding="utf-8",
    )
    targets = ["test_smoke.py"]
    cold = subprocess.run(
        [_sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *targets],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )
    daemon = TestDaemon()
    try:
        daemon.ensure_workers(1)
        assert len(daemon._workers) == 1
        rc, out = daemon.run(targets, str(tmp_path))
        assert rc == cold.returncode
        assert "1 failed" in out
        # Second run must reuse the same worker (no respawn).
        rc2, _ = daemon.run(targets, str(tmp_path))
        assert rc2 == cold.returncode
        assert daemon.spawn_count == 1
        assert len(daemon._workers) == 1
    finally:
        daemon.shutdown()
        assert daemon._workers == []


def test_ide_context_symbol_tools_and_parallel_search(tmp_path, monkeypatch):
    monkeypatch.setenv("AURA_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "a.py").write_text("def needle_fn():\n    return 'needle-value'\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("# needle-value in comment\nx = 1\n", encoding="utf-8")

    from aura.integrations.ide_context_server import IdeContext

    ctx = IdeContext(tmp_path)
    hits = ctx.search("needle-value")
    assert "a.py:2" in hits
    assert "b.py:1" in hits
    assert hits.index("a.py:2") < hits.index("b.py:1")
    symbols = ctx.symbol_search("needle_fn")
    assert "a.py:1-2" in symbols
    assert "needle_fn" in ctx.repo_map("needle")


def test_virtual_file_overlay_ram_staging_and_commit(tmp_path):
    from aura.core.virtual_file_overlay import VirtualFileOverlay

    # byte-level fixtures so assertions are newline/CRLF-safe
    (tmp_path / "a.txt").write_bytes(b"original\n")
    ov = VirtualFileOverlay(tmp_path)

    # Stage in RAM: disk untouched, read-through shows staged content.
    ov.stage_text("a.txt", "RAM edit\n")
    assert ov.read_text("a.txt") == "RAM edit\n"
    assert (tmp_path / "a.txt").read_bytes() == b"original\n"
    assert ov.has_staged("a.txt")
    orig, cur = ov.diff_preview("a.txt")
    assert orig == b"original\n"
    assert cur == b"RAM edit\n"

    # Discard reverts to disk (never modified).
    assert ov.discard("a.txt") is True
    assert ov.staged_paths() == []
    assert ov.read_text("a.txt") == "original\n"

    # Flush commits and removes the entry (disk authoritative).
    ov.stage_text("a.txt", "flushed\n")
    assert ov.flush("a.txt") is True
    assert (tmp_path / "a.txt").read_bytes() == b"flushed\n"
    assert ov.has_staged("a.txt") is False
    # Re-stage captures flushed bytes as original.
    ov.stage_text("a.txt", "second\n")
    assert ov.original_bytes("a.txt") == b"flushed\n"

    # Created file: original None, flush creates on disk.
    ov.stage_text("new.txt", "brand new\n")
    assert ov.original_bytes("new.txt") is None
    assert ov.flush("new.txt") is True
    assert (tmp_path / "new.txt").read_bytes() == b"brand new\n"

    # flush_all commits everything.
    ov.stage_text("a.txt", "x\n")
    ov.stage_text("new.txt", "y\n")
    assert ov.flush_all() == 2
    assert (tmp_path / "a.txt").read_bytes() == b"x\n"
    assert (tmp_path / "new.txt").read_bytes() == b"y\n"
    assert ov.staged_paths() == []

def test_virtual_file_overlay_path_escape_and_missing(tmp_path):
    from aura.core.virtual_file_overlay import OverlayError, VirtualFileOverlay

    (tmp_path / "ok.txt").write_bytes(b"ok\n")
    ov = VirtualFileOverlay(tmp_path)
    with pytest.raises(OverlayError):
        ov.stage_text("../escape.txt", "x")
    with pytest.raises(OverlayError):
        ov.read_text("nope.txt")
    assert ov.has_staged("../escape.txt") is False
    # Absolute-ish traversal via .. is blocked even when it resolves inside? no: outside blocked.
    assert ov.read_text("ok.txt") == "ok\n"  # overlay is byte-faithful (no newline translation)


def test_embedding_cache_incremental_and_search(tmp_path):
    from aura.core.embedding_cache import EmbeddingCache

    (tmp_path / "retry.py").write_text(
        "def retry_with_backoff(fn, attempts=3):\n"
        "    for i in range(attempts):\n"
        "        try:\n            return fn()\n        except Exception:\n            pass\n"
        "    return None\n",
        encoding="utf-8",
    )
    (tmp_path / "auth.py").write_text(
        "import hmac\n\n\ndef verify_token(token, secret):\n"
        "    return hmac.compare_digest(token, secret)\n",
        encoding="utf-8",
    )
    cache = EmbeddingCache(tmp_path / "emb.db")
    try:
        stats = cache.index_project(tmp_path)
        assert stats["changed"] == 2
        assert stats["chunks"] >= 2
        # Reindex with no edits -> nothing changed.
        again = cache.index_project(tmp_path)
        assert again["changed"] == 0 and again["chunks"] == 0

        retry_hits = cache.search(tmp_path, "retry with backoff on failure", limit=3)
        assert retry_hits and retry_hits[0].path == "retry.py"
        auth_hits = cache.search(tmp_path, "verify token hmac constant time", limit=3)
        assert auth_hits and auth_hits[0].path == "auth.py"

        # Edit a file -> that file re-chunks (changed == 1).
        (tmp_path / "retry.py").write_text(
            "def retry_with_backoff(fn, attempts=5):\n"
            "    for i in range(attempts):\n"
            "        try:\n            return fn()\n"
            "        except Exception:\n            pass\n"
            '    raise RuntimeError("failed")\n',
            encoding="utf-8",
        )
        edited = cache.index_project(tmp_path)
        assert edited["changed"] == 1
        post = cache.search(tmp_path, "retry backoff attempts", limit=2)
        assert post and post[0].path == "retry.py"
    finally:
        cache.close()


def test_hybrid_search_fuses_keyword_and_vector_channels(tmp_path):
    from aura.core.embedding_cache import EmbeddingCache

    (tmp_path / "zeta.py").write_text(
        "def quuxflib_thing():\n    return 'quuxflib'\n", encoding="utf-8"
    )
    (tmp_path / "alpha.py").write_text(
        "def totally_unrelated_fn():\n    return 42\n", encoding="utf-8"
    )
    cache = EmbeddingCache(tmp_path / "emb.db")
    try:
        cache.index_project(tmp_path)
        # Force the two channels to disagree: keyword channel finds zeta, the
        # vector channel is steered empty. RRF must still surface zeta, and the
        # pure semantic channel must not leak keyword-only hits.
        orig_vec = cache._vector_scores
        orig_kw = cache._fts5_keyword_hits
        cache._vector_scores = lambda base, query_vec: []
        cache._fts5_keyword_hits = lambda base, query, *, limit: orig_kw(
            base, query, limit=limit
        )
        try:
            hits = cache.search(tmp_path, "quuxflib", limit=5)
            assert hits and hits[0].path == "zeta.py"
            semantic = cache.search_semantic(tmp_path, "quuxflib", limit=5)
            assert semantic == []
        finally:
            cache._vector_scores = orig_vec
            cache._fts5_keyword_hits = orig_kw
    finally:
        cache.close()


def test_hash_embedder_deterministic_and_ordered():
    from aura.core.embedding_cache import _cosine, _hash_embed

    assert _hash_embed("same text") == _hash_embed("same text")
    assert _cosine(_hash_embed("a b c"), _hash_embed("a b c")) > 0.99
    # Related text should score clearly higher than unrelated text.
    related = _cosine(_hash_embed("retry backoff attempts failure"), _hash_embed("retry with backoff attempts"))
    unrelated = _cosine(_hash_embed("retry backoff attempts failure"), _hash_embed("zzz yyy qqq"))
    assert related > unrelated
    assert related > 0.1


def test_ide_semantic_search_tool(tmp_path):
    (tmp_path / "cache_test.py").write_text(
        "def parse_config(path):\n"
        "    with open(path) as f:\n"
        "        return f.read()\n",
        encoding="utf-8",
    )
    import aura.core.embedding_cache as ec

    # Point the per-process cache store at tmp to keep the test hermetic.
    original = ec._EMB_CACHE
    ec._EMB_CACHE = {}
    try:
        from aura.integrations.ide_context_server import IdeContext

        ctx = IdeContext(tmp_path)
        # Force indexing so search has content regardless of TTL timing.
        store = ctx._embedding_store()
        assert store is not None
        store.index_project(tmp_path)
        out = ctx.semantic_search("read a config file contents", limit=3)
        assert "cache_test.py" in out
        assert "parse_config" in out or "read" in out.lower()
    finally:
        ec._EMB_CACHE = original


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


def test_preview_search_replace_tool_dry_run(tmp_path):
    (tmp_path / "code.py").write_text("x = 1\nreturn x\n", encoding="utf-8")
    from aura.integrations.ide_context_server import IdeContext

    ctx = IdeContext(tmp_path)
    ok_patch = "<<<<<<< SEARCH\nx = 1\n=======\nx = 2\n>>>>>>> REPLACE"
    out = ctx.preview_search_replace("code.py", ok_patch)
    assert out.startswith("Preview OK")
    assert "-x = 1" in out and "+x = 2" in out
    assert (tmp_path / "code.py").read_text(encoding="utf-8") == "x = 1\nreturn x\n"

    fuzzy_patch = "<<<<<<< SEARCH\n    x=1\n=======\n    x = 3\n>>>>>>> REPLACE"
    assert ctx.preview_search_replace("code.py", fuzzy_patch).startswith("Preview OK")

    bad_patch = "<<<<<<< SEARCH\ny = 9\n=======\ny = 0\n>>>>>>> REPLACE"
    assert ctx.preview_search_replace("code.py", bad_patch).startswith("Preview FAILED")
    assert ctx.preview_search_replace("../outside.py", ok_patch).startswith("Error")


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
