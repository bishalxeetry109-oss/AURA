"""Context-window budget accounting and workspace index statistics.

Ports the web IDE's context inspector maths (``ContextInspectorPane.tsx``)
so the desktop chat composer and context sidebar can show the same numbers:

- token estimates use ``ceil(chars / 4)``;
- the budget bar turns amber at 65% of the context window and red at 85%;
- workspace index stats list file / dir / byte counts, the most common
  source languages and known entrypoint files.

All functions are pure filesystem/strng work with no Qt imports, so they can
be unit-tested headlessly and reused by any panel.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_NUM_CTX = 32768
WARN_PCT = 65
CRIT_PCT = 85

MAX_INDEX_FILES = 5000
MAX_ENTRYPOINTS = 6

# Directories never walked when building workspace index stats.
SKIP_DIRS = {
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
    "out",
    ".next",
    ".cache",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "target",
    ".idea",
    ".vscode",
}

# Extension -> language label for the "Top Languages" summary.
_LANGUAGE_BY_EXT = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TSX",
    ".js": "JavaScript",
    ".jsx": "JSX",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".rs": "Rust",
    ".go": "Go",
    ".java": "Java",
    ".kt": "Kotlin",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".swift": "Swift",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".bat": "Batch",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".md": "Markdown",
    ".sql": "SQL",
    ".lua": "Lua",
    ".dart": "Dart",
    ".vue": "Vue",
    ".svelte": "Svelte",
}

# Well-known entrypoint file names, matching the web IDE's keyFiles list.
ENTRYPOINT_NAMES = {
    "main.py",
    "app.py",
    "run.py",
    "manage.py",
    "server.py",
    "server.ts",
    "server.js",
    "index.ts",
    "index.js",
    "main.ts",
    "main.tsx",
    "main.js",
    "app.ts",
    "app.tsx",
    "package.json",
    "pyproject.toml",
    "setup.py",
    "Cargo.toml",
    "go.mod",
}

_OK = "ok"
_WARN = "warn"
_CRIT = "crit"


def estimate_tokens(text: str) -> int:
    """Rough token estimate: one token per 4 characters, rounded up."""
    if not text:
        return 0
    return (len(text) + 3) // 4


def budget_level(pct: int) -> str:
    """Colour tier for a budget percentage: ``ok``, ``warn`` or ``crit``."""
    if pct >= CRIT_PCT:
        return _CRIT
    if pct >= WARN_PCT:
        return _WARN
    return _OK


@dataclass(frozen=True)
class ContextBudget:
    """Token budget for the next prompt against the context window."""

    attachment_tokens: int
    history_tokens: int
    draft_tokens: int
    num_ctx: int

    @property
    def total_tokens(self) -> int:
        return self.attachment_tokens + self.history_tokens + self.draft_tokens

    @property
    def pct(self) -> int:
        return min(100, round(self.total_tokens / max(1, self.num_ctx) * 100))

    @property
    def level(self) -> str:
        return budget_level(self.pct)


def budget_summary(
    attachments: list[str] | None = None,
    history: list[str] | None = None,
    draft: str = "",
    num_ctx: int = DEFAULT_NUM_CTX,
) -> ContextBudget:
    """Sum token estimates for attachments, chat history and the draft prompt."""
    return ContextBudget(
        attachment_tokens=sum(estimate_tokens(a) for a in (attachments or [])),
        history_tokens=sum(estimate_tokens(h) for h in (history or [])),
        draft_tokens=estimate_tokens(draft),
        num_ctx=max(1, num_ctx),
    )


@dataclass(frozen=True)
class WorkspaceIndex:
    """Summary of a workspace tree, mirroring the web WorkspaceIndex card."""

    file_count: int = 0
    dir_count: int = 0
    total_bytes: int = 0
    top_languages: list[tuple[str, int]] = field(default_factory=list)
    entrypoints: list[str] = field(default_factory=list)
    truncated: bool = False


def session_digest(
    turns: list[tuple[str, str]],
    *,
    min_turns: int = 5,
    max_turns: int = 12,
    per_turn_chars: int = 240,
    total_chars: int = 1800,
) -> str:
    """Compact digest of earlier chat turns for long sessions.

    Returns an empty string while the session is still short. Once it reaches
    ``min_turns``, keeps the newest ``max_turns`` turns and trims each side so
    the digest never crowds the prompt budget.
    """
    if len(turns) < min_turns:
        return ""
    lines: list[str] = []
    for index, (prompt, reply) in enumerate(turns[-max_turns:], start=1):
        clean_prompt = " ".join(str(prompt or "").split())[:per_turn_chars]
        clean_reply = " ".join(str(reply or "").split())[:per_turn_chars]
        row = f"{index}. User: {clean_prompt}"
        if clean_reply:
            row += f" | Assistant: {clean_reply}"
        lines.append(row)
    text = "\n".join(lines)
    if len(text) > total_chars:
        text = text[-total_chars:]
    return text


_SESSION_FILE_RE = re.compile(
    r"(?<![\w/.-])(?:[\w.-]+/)*[\w.-]+\.(?:py|pyi|js|jsx|ts|tsx|json|toml|ya?ml|md"
    r"|html|css|rs|go|java|c|h|cpp|rb|sh)\b"
)
_SESSION_FAILURE_HINTS = (
    "traceback",
    "error",
    "failed",
    "failing",
    "exception",
    "assertionerror",
)


def _session_files(turns: list[tuple[str, str]]) -> list[str]:
    found: list[str] = []
    for prompt, reply in turns:
        for match in _SESSION_FILE_RE.findall(f"{prompt or ''} {reply or ''}"):
            if match not in found:
                found.append(match)
    return found


def _session_failures(turns: list[tuple[str, str]]) -> list[str]:
    failures: list[str] = []
    for _prompt, reply in reversed(turns):
        for raw in str(reply or "").splitlines():
            line = " ".join(raw.split())
            if not line:
                continue
            lowered = line.lower()
            if any(hint in lowered for hint in _SESSION_FAILURE_HINTS):
                failures.append(line[:120])
                break
        if len(failures) >= 3:
            break
    return failures


def compact_session_digest(
    turns: list[tuple[str, str]],
    *,
    max_tokens: int = 240,
    min_turns: int = 5,
    max_turns: int = 12,
    per_turn_chars: int = 160,
) -> str:
    """Token-measured, structured compaction of earlier chat turns.

    Keeps the session objective, files touched, recent failures, the next step
    and as many recent turns as fit inside ``max_tokens`` (measured with
    ``estimate_tokens``). Returns an empty string while the session is short.
    """
    if max_tokens <= 0:
        return ""
    turns = list(turns or [])
    if len(turns) < min_turns:
        return ""
    recent = turns[-max_turns:]
    lines: list[str] = []

    def fits(candidate: str) -> bool:
        return estimate_tokens(candidate) <= max_tokens

    objective = " ".join(str(recent[0][0] or "").split())[:200]
    if objective:
        line = f"Session objective: {objective}"
        if fits(line):
            lines.append(line)
    files = _session_files(recent)
    if files:
        line = "Files touched: " + ", ".join(files[:8])
        if fits("\n".join([*lines, line])):
            lines.append(line)
    failures = _session_failures(recent)
    if failures:
        line = "Recent failures: " + " | ".join(failures)
        if fits("\n".join([*lines, line])):
            lines.append(line)
    next_step = " ".join(str(recent[-1][1] or "").split())[:200]
    if next_step:
        line = f"Next step: {next_step}"
        if fits("\n".join([*lines, line])):
            lines.append(line)

    rows: list[tuple[int, str]] = []
    for index in range(len(recent), 0, -1):
        prompt, reply = recent[index - 1]
        clean_prompt = " ".join(str(prompt or "").split())[:per_turn_chars]
        clean_reply = " ".join(str(reply or "").split())[:per_turn_chars]
        row = f"{index}. User: {clean_prompt}"
        if clean_reply:
            row += f" | Assistant: {clean_reply}"
        candidate_rows = sorted([*rows, (index, row)])
        candidate = "\n".join([*lines, *(text for _, text in candidate_rows)])
        if not fits(candidate):
            continue
        rows = candidate_rows
    lines.extend(text for _, text in rows)
    return "\n".join(lines)


def format_bytes(num: int) -> str:
    """Human-readable byte size, matching the web ``formatBytes`` helper."""
    size = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def workspace_index_stats(root: str | os.PathLike[str] | None) -> WorkspaceIndex:
    """Walk ``root`` (bounded) and summarise files, dirs, languages, entrypoints."""
    if not root:
        return WorkspaceIndex()
    base = Path(root)
    if not base.is_dir():
        return WorkspaceIndex()

    files = 0
    dirs = 0
    total_bytes = 0
    ext_counts: Counter[str] = Counter()
    entrypoints: list[str] = []
    truncated = False

    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        dirs += len(dirnames)
        rel_dir = Path(dirpath).relative_to(base)
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            files += 1
            if files > MAX_INDEX_FILES:
                truncated = True
                break
            path = Path(dirpath) / name
            try:
                total_bytes += path.stat().st_size
            except OSError:
                pass
            ext = path.suffix.lower()
            if ext in _LANGUAGE_BY_EXT:
                ext_counts[_LANGUAGE_BY_EXT[ext]] += 1
            if name in ENTRYPOINT_NAMES and len(entrypoints) < MAX_ENTRYPOINTS:
                entrypoints.append(str(rel_dir / name) if str(rel_dir) != "." else name)
        if truncated:
            break

    top = ext_counts.most_common(6)
    return WorkspaceIndex(
        file_count=min(files, MAX_INDEX_FILES),
        dir_count=dirs,
        total_bytes=total_bytes,
        top_languages=top,
        entrypoints=entrypoints,
        truncated=truncated,
    )
