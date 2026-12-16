"""Tests for local project memory: scan, storage and prompt context."""
from __future__ import annotations

from pathlib import Path

from aura.core.project_index import ProjectMemoryService, rank_facts, scan_project
from aura.storage.db import Storage


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    (root / "src" / "util.py").write_text("X = 1\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "dep.js").write_text("noop\n", encoding="utf-8")
    (root / ".env").write_text("API_KEY=super-secret\n", encoding="utf-8")
    (root / "key.pem").write_text("secret\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[tool.pytest.ini_options]\n[tool.ruff]\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text("# Demo Project\n\nA demo.\n", encoding="utf-8")
    return root


def test_scan_counts_sources_and_skips_noise(tmp_path: Path) -> None:
    root = _project(tmp_path)
    result = scan_project(root)
    assert result.file_count >= 4
    assert result.languages.get("Python") == 2
    facts = " ".join(f.content for f in result.facts)
    assert "Python: 2 files" in facts
    assert "demo" in facts.lower()
    assert "python -m pytest" in facts
    assert "python -m ruff check ." in facts
    assert "Demo Project" in facts
    assert ".env" in result.skipped
    assert "key.pem" in result.skipped
    assert all("super-secret" not in f.content for f in result.facts)


def test_scan_does_not_read_ignored_folders(tmp_path: Path) -> None:
    root = _project(tmp_path)
    result = scan_project(root)
    assert all("node_modules" not in f.content for f in result.facts)
    assert result.languages.get("JavaScript") is None


def test_memory_persists_and_is_project_scoped(tmp_path: Path) -> None:
    root = _project(tmp_path)
    db = tmp_path / "state.db"
    service = ProjectMemoryService(Storage(db))
    result = service.refresh(root)
    assert result.facts

    reopened = ProjectMemoryService(Storage(db))
    rows = reopened.facts(root)
    assert len(rows) == len(result.facts)
    assert any("Python: 2 files" in r.content for r in rows)

    other = tmp_path / "other"
    other.mkdir()
    assert reopened.facts(other) == []


def test_refresh_replaces_stale_facts(tmp_path: Path) -> None:
    root = _project(tmp_path)
    service = ProjectMemoryService(Storage(tmp_path / "state.db"))
    service.refresh(root)
    assert "Python: 2 files" in service.context_for(root)
    (root / "src" / "app.py").unlink()
    service.refresh(root)
    context = service.context_for(root)
    assert "Python: 1 files" in context
    assert "Python: 2 files" not in context
    assert len(service.facts(root)) == len(service.context_for(root, limit=100).splitlines())


def test_context_lists_facts_with_source(tmp_path: Path) -> None:
    root = _project(tmp_path)
    service = ProjectMemoryService(Storage(tmp_path / "state.db"))
    service.refresh(root)
    context = service.context_for(root)
    assert "Python: 2 files" in context
    assert "(scan)" in context
    facts = service.facts(root)
    ranked = rank_facts(facts, "python")
    assert ranked and "Python" in ranked[0].content


def test_context_for_none_root_is_empty(tmp_path: Path) -> None:
    service = ProjectMemoryService(None)
    assert service.context_for(None) == ""
    assert service.facts(tmp_path / "missing") == []
