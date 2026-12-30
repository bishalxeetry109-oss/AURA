"""Incremental FTS triggers keep both indexes searchable with no full rebuild."""
from __future__ import annotations

from pathlib import Path

from aura.core.symbol_index import SymbolIndex


def test_symbol_fts_tracks_updates_and_deletes(tmp_path: Path) -> None:
    source = tmp_path / "mod.py"
    source.write_text("def alpha_symbol():\n    return 1\n", encoding="utf-8")
    index = SymbolIndex(tmp_path / "symbols.db")
    try:
        assert index.index_file(tmp_path, source) == 1
        assert [s.name for s in index.search(tmp_path, "alpha_symbol")] == ["alpha_symbol"]

        source.write_text("def beta_symbol():\n    return 2\n", encoding="utf-8")
        assert index.index_file(tmp_path, source) == 1
        assert [s.name for s in index.search(tmp_path, "beta_symbol")] == ["beta_symbol"]
        assert "alpha_symbol" not in [s.name for s in index.search(tmp_path, "alpha_symbol")]

        index.remove_file(tmp_path, source)
        assert index.search(tmp_path, "beta_symbol") == []
    finally:
        index.close()
