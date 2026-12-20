"""Repo rules autogeneration: writes missing files, never clobbers."""
from __future__ import annotations

from pathlib import Path

from aura.core import repo_rules


def test_ensure_repo_rules_writes_missing_files(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = ["requests"]\n',
        encoding="utf-8",
    )
    written = repo_rules.ensure_repo_rules(tmp_path)
    names = {p.name for p in written}
    assert names == {"AGENTS.md", "workflow.md", "autonomous-loop.md"}
    agents = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "pyproject.toml" in agents or "Python package" in agents
    assert ".kilocode/rules/workflow.md" in agents
    assert repo_rules.has_agent_rules(tmp_path)


def test_ensure_repo_rules_is_idempotent_and_preserves_edits(tmp_path: Path) -> None:
    repo_rules.ensure_repo_rules(tmp_path)
    agents = tmp_path / "AGENTS.md"
    agents.write_text("# hand-written rules\n", encoding="utf-8")
    second = repo_rules.ensure_repo_rules(tmp_path)
    assert second == []
    assert agents.read_text(encoding="utf-8") == "# hand-written rules\n"


def test_has_agent_rules_detects_existing(tmp_path: Path) -> None:
    assert not repo_rules.has_agent_rules(tmp_path)
    (tmp_path / ".kilorules").write_text("rules", encoding="utf-8")
    assert repo_rules.has_agent_rules(tmp_path)


def test_ensure_repo_rules_skips_non_dir(tmp_path: Path) -> None:
    assert repo_rules.ensure_repo_rules(tmp_path / "missing") == []


def test_ensure_agent_templates_writes_kilo_subagents(tmp_path: Path) -> None:
    written = repo_rules.ensure_agent_templates(tmp_path)
    names = {p.name for p in written}
    assert names == {"tester.md", "reviewer.md"}
    tester = (tmp_path / ".kilo" / "agents" / "tester.md").read_text(encoding="utf-8")
    assert "mode: subagent" in tester
    assert tester.startswith("---")
    assert repo_rules.has_agent_templates(tmp_path)


def test_ensure_agent_templates_never_overwrites(tmp_path: Path) -> None:
    repo_rules.ensure_agent_templates(tmp_path)
    custom = tmp_path / ".kilo" / "agents" / "tester.md"
    custom.write_text("# my own tester\n", encoding="utf-8")
    assert repo_rules.ensure_agent_templates(tmp_path) == []
    assert custom.read_text(encoding="utf-8") == "# my own tester\n"
    # A custom-named agent file still counts as existing templates.
    (tmp_path / ".kilo" / "agents" / "docs.md").write_text("x", encoding="utf-8")
    fresh = tmp_path / "other"
    fresh.mkdir()
    assert not repo_rules.has_agent_templates(fresh)
