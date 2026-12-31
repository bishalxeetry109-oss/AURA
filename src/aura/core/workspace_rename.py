"""Workspace-wide identifier rename helpers (VS Code Rename Symbol parity)."""
from __future__ import annotations

import os
import re
from pathlib import Path

IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "dist",
    "build",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".idea",
    ".vscode",
    ".next",
    "target",
    "site-packages",
}

TEXT_SUFFIXES = {
    ".py",
    ".pyw",
    ".pyi",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".json",
    ".css",
    ".scss",
    ".less",
    ".html",
    ".htm",
    ".md",
    ".markdown",
    ".txt",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".sh",
    ".bash",
    ".ps1",
    ".java",
    ".kt",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".hpp",
    ".go",
    ".rs",
    ".rb",
    ".php",
    ".sql",
    ".xml",
}

TEXT_NAMES = {"makefile", "dockerfile", "procfile", "requirements.txt"}
MAX_BYTES = 1_000_000


def identifier_pattern(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])")


def _read_text(path: Path) -> str | None:
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError):
        return None


def iter_candidate_files(roots: list[str] | list[Path]):
    seen: set[Path] = set()
    for root in roots:
        root_path = Path(root)
        if not root_path.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root_path):
            dirnames[:] = sorted(
                name for name in dirnames if name not in IGNORE_DIRS and not name.startswith(".")
            )
            for name in sorted(filenames):
                path = Path(dirpath) / name
                lower = name.lower()
                if lower not in TEXT_NAMES and path.suffix.lower() not in TEXT_SUFFIXES:
                    continue
                try:
                    resolved = path.resolve()
                    if resolved in seen or resolved.stat().st_size > MAX_BYTES:
                        continue
                except OSError:
                    continue
                seen.add(resolved)
                yield resolved


def find_occurrences(roots: list[str] | list[Path], old_name: str) -> list[tuple[Path, int]]:
    if not old_name:
        return []
    pattern = identifier_pattern(old_name)
    matches: list[tuple[Path, int]] = []
    for path in iter_candidate_files(roots):
        text = _read_text(path)
        if text is None:
            continue
        count = len(pattern.findall(text))
        if count:
            matches.append((path, count))
    return matches


def apply_rename(
    roots: list[str] | list[Path], old_name: str, new_name: str
) -> tuple[int, int, list[Path]]:
    """Rename ``old_name`` to ``new_name`` across the workspace.

    Returns (files_changed, occurrences_changed, changed_paths).
    """
    if not old_name or not new_name or old_name == new_name:
        return 0, 0, []
    pattern = identifier_pattern(old_name)
    files_changed = 0
    occurrences = 0
    changed: list[Path] = []
    for path, _count in find_occurrences(roots, old_name):
        text = _read_text(path)
        if text is None:
            continue
        new_text, hits = pattern.subn(new_name, text)
        if not hits or new_text == text:
            continue
        try:
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(new_text)
        except OSError:
            continue
        files_changed += 1
        occurrences += hits
        changed.append(path)
    return files_changed, occurrences, changed
