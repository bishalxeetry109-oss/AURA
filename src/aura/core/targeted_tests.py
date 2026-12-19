"""Derive targeted pytest commands from changed files.

Pure logic (no Qt, no subprocess): callers pass the changed repo-relative
paths and the workspace root. The Checks panel and the agent verify loop
share this so iteration runs only the affected tests instead of the whole
suite on every edit.
"""
from __future__ import annotations

from pathlib import Path

_IGNORED_PARTS = {".pytest_cache", "__pycache__", ".git", "node_modules"}
_TEST_DIR_PARTS = {"tests", "test"}


def _normalize(path: str) -> str:
    rel = path.replace("\\", "/").strip()
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


def derive_targeted_tests(changed_paths: list[str], root: str | Path | None = None) -> list[str]:
    """Map changed files to existing test files, deduplicated, order-preserved.

    - A changed file under a ``tests/`` tree maps to itself.
    - Any other ``<name>.py`` maps to ``tests/unit/test_<name>.py`` or
      ``tests/ui/test_<name>.py`` when that file exists under ``root``.
    - When ``root`` is None, existence cannot be checked, so the conventional
      ``tests/unit/test_<name>.py`` path is returned for source files.
    """
    root_path = Path(root) if root is not None else None
    out: list[str] = []
    seen: set[str] = set()

    def _add(rel: str) -> None:
        if rel not in seen:
            seen.add(rel)
            out.append(rel)

    for raw in changed_paths or []:
        rel = _normalize(str(raw))
        if not rel or not rel.endswith(".py"):
            continue
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if any(part in _IGNORED_PARTS for part in parts):
            continue
        if any(part in _TEST_DIR_PARTS for part in parts[:-1]):
            _add(rel)
            continue
        stem = Path(parts[-1]).stem
        if stem.startswith("test_"):
            stem = stem[len("test_") :]
        candidates = [f"tests/unit/test_{stem}.py", f"tests/ui/test_{stem}.py"]
        if root_path is None:
            _add(candidates[0])
            continue
        matched = [c for c in candidates if (root_path / c).is_file()]
        for candidate in matched or candidates[:1]:
            _add(candidate)
    return out


def targeted_pytest_command(changed_paths: list[str], root: str | Path | None = None) -> str:
    """Full-suite fallback when no targeted test file can be derived."""
    targets = derive_targeted_tests(changed_paths, root)
    targets = [t for t in targets if " " not in t]
    if not targets:
        return "python -m pytest -q"
    return "python -m pytest -q " + " ".join(targets)
