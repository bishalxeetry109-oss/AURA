"""Overlay-aware symbol search and repo map (unsaved editor buffers)."""
from __future__ import annotations

import json
from pathlib import Path

from aura.integrations.ide_context_server import IdeContext


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "app.py").write_text(
        "def old_handler():\n    return 1\n\nclass DiskOnly:\n    pass\n",
        encoding="utf-8",
    )
    return root


def test_symbol_search_prefers_unsaved_overlay(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    overlay = tmp_path / "overlay.json"
    overlay.write_text(
        json.dumps(
            {
                "root": str(root),
                "files": {
                    "app.py": "def new_handler():\n    return 2\n\nclass Fresh:\n    pass\n"
                },
            }
        ),
        encoding="utf-8",
    )
    ctx = IdeContext(root, overlay_path=str(overlay))
    assert "new_handler" in ctx.symbol_search("new_handler")
    assert "Fresh" in ctx.symbol_search("Fresh")
    assert ctx.symbol_search("old_handler").startswith("No symbols")
    assert ctx.symbol_search("DiskOnly").startswith("No symbols")


def test_repo_map_uses_overlay_symbols(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    overlay = tmp_path / "overlay.json"
    overlay.write_text(
        json.dumps(
            {
                "root": str(root),
                "files": {"app.py": "def revised_function(x):\n    return x\n"},
            }
        ),
        encoding="utf-8",
    )
    ctx = IdeContext(root, overlay_path=str(overlay))
    text = ctx.repo_map()
    assert "revised_function" in text
    assert "old_handler" not in text


def test_without_overlay_disk_symbols_still_work(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    ctx = IdeContext(root)
    assert "old_handler" in ctx.symbol_search("old_handler")
    assert "old_handler" in ctx.repo_map()


def test_semantic_search_finds_unsaved_buffer_content(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    overlay = tmp_path / "overlay.json"
    overlay.write_text(
        json.dumps(
            {
                "root": str(root),
                "files": {
                    "app.py": "def unsaved_payment_reconciliation():\n    return 'zebra quokka'\n"
                },
            }
        ),
        encoding="utf-8",
    )
    ctx = IdeContext(root, overlay_path=str(overlay))
    result = ctx.semantic_search("unsaved_payment_reconciliation zebra quokka")
    assert "unsaved_payment_reconciliation" in result
    assert "app.py" in result
