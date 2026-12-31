"""Regression tests for the coding-agent latency audit optimizations."""
from __future__ import annotations

from pathlib import Path

from aura.core.symbol_index import SymbolIndex


def test_symbol_merkle_diff_skips_hashing_unchanged_files(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "mod.py").write_text("def unchanged():\n    return 1\n", encoding="utf-8")
    index = SymbolIndex(tmp_path / "symbols.db")
    try:
        index.index_project(tmp_path)

        def fail_hash(_path):
            raise AssertionError("unchanged file was hashed")

        monkeypatch.setattr(index, "hash_file", fail_hash)
        assert index.merkle_diff(tmp_path) == {"changed": [], "deleted": []}
    finally:
        index.close()


