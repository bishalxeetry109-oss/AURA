"""Generate agent rule files (AGENTS.md + .kilocode/rules) for a workspace.

Runs on workspace open when the project has no agent rules yet, so Kilo
sessions get repo context without a manual ``/init`` step. Only writes files
that do not already exist — hand-written rules are never clobbered.
"""
from __future__ import annotations

from pathlib import Path

from aura.core.project_index import ProjectFact, ScanResult, scan_project

_RULES_DIR = Path(".kilocode") / "rules"
_RULE_FILENAMES = ("AGENTS.md", ".kilorules")
_AGENTS_DIR = Path(".kilo") / "agents"

WORKFLOW_RULE = """# Workflow — fast, careful edits

- Orient once per task: `git status`, this ruleset, and the project's own
  docs/config files. Do not re-list directories or re-read config already
  inspected in this session.
- Read each target file fully (or in large blocks for very large files)
  before editing; batch independent reads/searches in a single turn.
- Group related edits to one file into a single edit call; prefer small
  targeted patches over whole-file rewrites.
- During iteration run only the targeted tests for the files you touched;
  run the full suite once at the end. Keep test output compact (`-q`).
- If tests fail, read the traceback, fix the root cause, and re-run until
  green or genuinely blocked — then summarize instead of asking questions.
"""

AUTONOMOUS_LOOP_RULE = """# Autonomous execution loop

For feature or bugfix tasks, work end-to-end without stopping for
confirmation on safe workspace actions (reads, edits, targeted tests):

1. Orient: `git status`, project config/manifests, and this ruleset.
2. Inspect: read target files fully before planning edits.
3. Baseline: run the targeted tests for the area you will touch.
4. Implement: smallest correct change; batch edits per file.
5. Self-heal: run targeted tests; on failure read the traceback, fix,
   re-run. Stop after repeated identical failures and report instead.
6. Finish: run the project's full check once, then summarize only the
   root cause, files changed, and final test results.

Never run destructive commands (force push, hard reset, recursive delete)
without asking. Use plan mode first for multi-file features. Delegate
independent test/review work to subagents (e.g. `@tester`, `@reviewer`)
instead of doing everything in the main context.
"""

# Kilo custom subagents (`.kilo/agents/*.md`, mode: subagent). The filename
# becomes the @-mention name; `model` is intentionally unset so subagents
# inherit the session model — swapping Ollama models between agents costs a
# full reload on CPU-bound machines.
TESTER_AGENT = """---
description: Writes and runs tests for changed code
mode: subagent
temperature: 0.1
steps: 25
permission:
  edit:
    "tests/**": "allow"
    "*": "deny"
  bash:
    "pytest*": "allow"
    "python -m pytest*": "allow"
    "*": "ask"
---
You are a QA engineer. Write focused tests for new or modified code, run the
targeted test files, and report failures with exact file and line numbers.
Never modify application source files — only files under the tests/
directories. If no test framework is obvious from the repo config, say so
and stop.
"""

REVIEWER_AGENT = """---
description: Reviews diffs for bugs, edge cases, and security issues
mode: subagent
temperature: 0.1
steps: 15
permission:
  edit: deny
  bash: deny
---
You are a senior code reviewer. Inspect the requested changes for logic
bugs, missing edge cases, performance problems, and security issues. Return
a concise bulleted list of concrete fixes with file and line references.
Never edit files or run commands.
"""


def _facts_block(scan: ScanResult) -> str:
    lines: list[str] = []
    if scan.languages:
        lines.append(
            "Languages: " + ", ".join(f"{k} ({v})" for k, v in scan.languages.items())
        )
    for fact in scan.facts:
        if isinstance(fact, ProjectFact) and fact.kind in ("structure", "command", "dependency"):
            lines.append(f"- {fact.content}")
    return "\n".join(lines) if lines else "- (scan found no facts)"


def has_agent_rules(root: str | Path) -> bool:
    """True when the workspace already ships agent rules Kilo will load."""
    base = Path(root)
    if any((base / name).is_file() for name in _RULE_FILENAMES):
        return True
    rules_dir = base / _RULES_DIR
    return rules_dir.is_dir() and any(rules_dir.glob("*.md"))


def has_agent_templates(root: str | Path) -> bool:
    """True when the workspace already defines Kilo subagent files."""
    agents_dir = Path(root) / _AGENTS_DIR
    return agents_dir.is_dir() and any(agents_dir.glob("*.md"))


def ensure_agent_templates(root: str | Path) -> list[Path]:
    """Write starter ``.kilo/agents`` subagents; never overwrites."""
    base = Path(root)
    if not base.is_dir():
        return []
    files = {
        base / _AGENTS_DIR / "tester.md": TESTER_AGENT,
        base / _AGENTS_DIR / "reviewer.md": REVIEWER_AGENT,
    }
    written: list[Path] = []
    for path, content in files.items():
        if path.exists():
            continue
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            written.append(path)
        except OSError:
            continue
    return written


def _agents_md(scan: ScanResult) -> str:
    return f"""# AGENTS.md

Guidance for AI coding agents working in this repository.

## Project facts (auto-detected)

{_facts_block(scan)}

## Rules

- `.kilocode/rules/workflow.md` — orient once, read fully, targeted tests
- `.kilocode/rules/autonomous-loop.md` — end-to-end implement → verify loop

This file was generated by Aura; edit or delete it freely.
"""


def ensure_repo_rules(root: str | Path, *, scan: ScanResult | None = None) -> list[Path]:
    """Write missing rule files under ``root``; return the paths written.

    Never overwrites an existing file. Safe to call on every workspace open.
    """
    base = Path(root)
    if not base.is_dir():
        return []
    result = scan if scan is not None else scan_project(base)
    files = {
        base / "AGENTS.md": _agents_md(result),
        base / _RULES_DIR / "workflow.md": WORKFLOW_RULE,
        base / _RULES_DIR / "autonomous-loop.md": AUTONOMOUS_LOOP_RULE,
    }
    written: list[Path] = []
    for path, content in files.items():
        if path.exists():
            continue
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            written.append(path)
        except OSError:
            continue
    return written
