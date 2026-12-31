"""Test discovery and result normalization for the Test Explorer (UI-17).

Discovery parses Python files with ``ast`` (no execution). Execution uses the
shared ``TaskRunner``/``ProcessSupervisor`` and only treats a run as passed
when the runner reports a zero exit code with no failed tests.
"""
from __future__ import annotations

import ast
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from aura.core.task_runner import ProjectTask

_SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "build",
    "dist",
}


@dataclass
class TestItem:
    path: str
    name: str
    line: int
    framework: str = "pytest"

    @property
    def node_id(self) -> str:
        return f"{self.path}::{self.name}"


def discover_tests(root: str | Path, *, max_files: int = 400) -> list[TestItem]:
    """Find Python test functions and Test* methods using static parsing."""
    base = Path(root)
    if not base.is_dir():
        return []
    items: list[TestItem] = []
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for name in sorted(filenames):
            if scanned >= max_files:
                break
            if not (name.startswith("test_") or name.endswith("_test.py")):
                continue
            path = Path(dirpath) / name
            scanned += 1
            try:
                tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            rel = path.relative_to(base).as_posix()
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                    items.append(TestItem(rel, node.name, node.lineno))
                elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                    for child in node.body:
                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith(
                            "test_"
                        ):
                            items.append(TestItem(rel, f"{node.name}::{child.name}", child.lineno))
        if scanned >= max_files:
            break
    return items


def parse_pytest_summary(output: str) -> dict:
    """Normalize pytest's ``-q`` summary line into structured counts."""
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    for key, pattern in (
        ("passed", r"(\d+) passed"),
        ("failed", r"(\d+) failed"),
        ("skipped", r"(\d+) skipped"),
        ("errors", r"(\d+) error"),
    ):
        match = re.search(pattern, output)
        if match:
            counts[key] = int(match.group(1))
    failures: list[dict] = []
    for line in output.splitlines():
        match = re.match(r"^FAILED\s+(\S+?)(?:::(\S+))?\s+-\s+(.+)$", line.strip())
        if not match:
            continue
        failures.append(
            {
                "path": match.group(1),
                "name": match.group(2) or "",
                "message": match.group(3).strip(),
            }
        )
    return {"counts": counts, "failures": failures}


def build_pytest_task(root: str | Path, target: str = "") -> ProjectTask:
    """Create the task that runs pytest for the whole project or one target."""
    base = Path(root)
    args = ["-m", "pytest", "-q"]
    if target:
        args.append(target)
    return ProjectTask(
        id=f"pytest:{target or 'all'}",
        label=f"Test: {target or 'pytest'}",
        kind="test",
        command=sys.executable or "python",
        args=args,
        cwd=str(base),
        source="pyproject.toml" if (base / "pyproject.toml").is_file() else "workspace",
    )


def failures_to_problems(failures: list[dict], root: str | Path) -> list[dict]:
    """Convert parsed pytest failures into Problems-panel rows."""
    base = Path(root)
    rows: list[dict] = []
    for failure in failures:
        rel = str(failure.get("path") or "")
        line = 1
        full = base / rel
        name = str(failure.get("name") or "")
        if name:
            root_name = name.split("::")[-1]
            try:
                for index, text in enumerate(full.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if f"def {root_name}" in text:
                        line = index
                        break
            except OSError:
                pass
        rows.append(
            {
                "path": str(full),
                "line": line,
                "column": 1,
                "severity": 1,
                "message": f"{name}: {failure.get('message', 'test failed')}".strip(": "),
                "source": "pytest",
            }
        )
    return rows
