"""Ripgrep-backed code search with graceful fallback to naive substring walk.

Provides `ripgrep_search` which uses `rg --json` when ripgrep is available on
PATH, falling back to a Python substring walk otherwise. All output is bounded
and deduplicated so agent prompts never overflow.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from aura.core.project_index import IGNORE_DIRS, _is_secret


@dataclass(frozen=True)
class SearchHit:
    path: str  # repo-relative path
    line: int
    text: str  # trimmed line text, max 200 chars


def _which_rg() -> str | None:
    """Return the ripgrep executable path, or None if not available."""
    return shutil.which("rg")


def _iter_text_files(root: Path, max_files: int = 400) -> list[tuple[Path, str]]:
    """Walk the workspace, returning (absolute_path, repo_relative) for text files."""
    results: list[tuple[Path, str]] = []
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
        base = Path(dirpath)
        for name in sorted(filenames):
            if count >= max_files:
                return results
            path = base / name
            try:
                rel = path.resolve().relative_to(root).as_posix()
            except (OSError, ValueError):
                continue
            if _is_secret(name):
                continue
            results.append((path, rel))
            count += 1
    return results


def _fallback_walk(
    root: Path,
    query: str,
    limit: int,
) -> list[SearchHit]:
    """Naive substring search across text files (the previous implementation)."""
    needle = query.strip().lower()
    hits: list[SearchHit] = []
    files = [(p, r) for p, r in _iter_text_files(root) if _is_text_file(p)]
    for path, rel in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if needle in line.lower():
                hits.append(SearchHit(path=rel, line=lineno, text=line.strip()[:200]))
                if len(hits) >= limit:
                    return hits
    return hits


def _is_text_file(path: Path) -> bool:
    """Best-effort text detection mirroring ide_context_server._is_text_path."""
    name = path.name.lower()
    if name in {"makefile", "dockerfile", "procfile", "license", "notice", "authors"}:
        return True
    suffix = path.suffix.lower()
    text_suffixes = {
        ".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java", ".c", ".h",
        ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift", ".kt", ".kts", ".scala",
        ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".sql", ".html", ".css",
        ".scss", ".less", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
        ".conf", ".xml", ".md", ".markdown", ".rst", ".txt", ".env.example",
        ".gitignore", ".dockerignore", ".editorconfig", ".lua", ".r", ".m",
        ".mm", ".vue", ".svelte", ".ex", ".exs", ".erl", ".hs", ".clj", ".fs",
        ".fsx", ".dart", ".groovy", ".gradle", ".make", ".mk", ".cmake", ".proto",
    }
    if suffix in text_suffixes:
        return True
    try:
        if path.stat().st_size > 512_000:
            return False
        with path.open("rb") as handle:
            head = handle.read(8192)
        return b"\0" not in head
    except OSError:
        return False


def ripgrep_search(
    root: str | Path,
    query: str,
    *,
    limit: int = 20,
    max_files: int = 400,
) -> list[SearchHit]:
    """Search for ``query`` (case-insensitive substring) across the workspace.

    Uses ripgrep (`rg --json`) when available; falls back to a Python walk
    otherwise. Results are deduplicated by (path, line) and capped at ``limit``.
    """
    root = Path(root).resolve()
    if not root.is_dir():
        return []

    needle = query.strip()
    if not needle:
        return []

    rg = _which_rg()
    if rg is not None:
        try:
            return _ripgrep(rg, root, needle, limit, max_files)
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            # Fall through to the naive walk if ripgrep misbehaves.
            pass

    return _fallback_walk(root, needle, limit)


def _ripgrep(
    rg: str,
    root: Path,
    needle: str,
    limit: int,
    max_files: int,
) -> list[SearchHit]:
    """Run `rg --json --ignore-case --no-heading` and parse hits."""
    ignore_args: list[str] = []
    for d in sorted(IGNORE_DIRS):
        ignore_args.extend(["--glob", f"!{d}"])

    cmd = [
        rg,
        "--json",
        "--ignore-case",
        "--no-heading",
        "--max-count", str(limit),
        "--max-files", str(max_files),
        needle,
        str(root),
        *ignore_args,
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    if proc.returncode not in (0, 1):
        # rg returns 1 when no matches; anything else is an error.
        raise subprocess.SubprocessError(f"rg exited {proc.returncode}")

    seen: set[tuple[str, int]] = set()
    hits: list[SearchHit] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") != "match":
            continue
        data = event.get("data", {})
        path_obj = data.get("path", {})
        abs_path = path_obj.get("absolute", "")
        try:
            rel = Path(abs_path).resolve().relative_to(root).as_posix()
        except (OSError, ValueError):
            continue
        lines = data.get("lines", {})
        line_text = lines.get("text", "").strip()[:200]
        line_no = lines.get("line_number", 0)
        key = (rel, line_no)
        if key in seen:
            continue
        seen.add(key)
        hits.append(SearchHit(path=rel, line=line_no, text=line_text))
        if len(hits) >= limit:
            break
    return hits


def format_hits(hits: list[SearchHit], query: str) -> str:
    """Format search hits as plain text for agent/tool output."""
    if not hits:
        return f"No matches for {query!r}."
    lines = [f"{h.path}:{h.line}: {h.text}" for h in hits]
    return "\n".join(lines)


# Backwards-compatible alias used by the IDE context server.
search_code = ripgrep_search
