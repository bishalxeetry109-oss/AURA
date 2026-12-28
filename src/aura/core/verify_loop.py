"""Auto-verify loop decisions (pure logic + git changed-path helper).

Used by the chat panel after a Kilo turn completes: run targeted tests, and
when they fail, auto-send one compact follow-up asking Kilo to fix them —
bounded by a retry cap and an identical-failure loop guard.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

_MAX_COMPACT_CHARS = 4000
_SUMMARY_MARKER = "short test summary info"


def git_changed_paths(root: str | Path) -> list[str]:
    """Repo-relative changed paths (`git status --porcelain`); [] on any error."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    paths: list[str] = []
    for line in (proc.stdout or "").splitlines():
        entry = line[3:].strip() if len(line) > 3 else ""
        if " -> " in entry:  # rename: keep the new path
            entry = entry.rsplit(" -> ", 1)[-1].strip()
        if entry:
            paths.append(entry.strip('"'))
    return paths


def _normalize_line(line: str) -> str:
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line).strip()
    text = re.sub(r"\(\d+(?:\.\d+)?\s*(?:ms|s)\)", "", text)  # timing noise
    text = re.sub(r"0x[0-9a-fA-F]+", "0x", text)  # object addresses
    return text


def _js_failure_line(line: str) -> str:
    """Normalize a Jest/Vitest/TAP failure line, or return '' if unrelated."""
    if line.startswith("FAIL "):
        return "FAIL " + line[5:].strip()
    if line.startswith(("× ", "✕ ", "✗ ")):
        return line[2:].strip()
    if line.startswith("● "):
        return line[2:].strip()
    if line.startswith("not ok "):
        return line[7:].strip()
    if (line.startswith("Test Files ") or line.startswith("Tests ")) and "failed" in line.lower():
        return line
    return ""


def failure_signature(output: str) -> str:
    """Stable signature of failing pytest or JS test lines ('' if none)."""
    pytest_lines: list[str] = []
    js_lines: list[str] = []
    in_summary = False
    for raw in (output or "").splitlines():
        line = _normalize_line(raw)
        if _SUMMARY_MARKER in line:
            in_summary = True
            continue
        if line.startswith("==") and in_summary and "summary" not in line.lower():
            in_summary = False
        if in_summary and (line.startswith("FAILED") or line.startswith("ERROR")):
            pytest_lines.append(line)
            continue
        if not in_summary and line.startswith("FAILED ") and "::" in line:
            pytest_lines.append(line)
            continue
        js_line = _js_failure_line(line)
        if js_line:
            js_lines.append(js_line)
    lines = pytest_lines or js_lines
    if not lines:
        return ""
    joined = "\n".join(sorted(set(lines)))
    return hashlib.sha256(joined.encode("utf-8", errors="replace")).hexdigest()[:16]


def compact_failures(output: str, *, limit: int = _MAX_COMPACT_CHARS) -> str:
    """Compact failure text for an auto follow-up prompt (tail-bounded)."""
    text = output or ""
    idx = text.rfind(_SUMMARY_MARKER)
    excerpt = text[idx:] if idx >= 0 else "\n".join(text.splitlines()[-40:])
    excerpt = excerpt.strip()
    if len(excerpt) > limit:
        excerpt = excerpt[-limit:]
    return excerpt


def model_check_failure(
    payload: object, workspace_root: str | Path, *, since: float = 0.0
) -> tuple[int, str, str] | None:
    """Return (exit_code, label, output) for a failing model-run check since `since`."""
    if not isinstance(payload, dict) or payload.get("ok") is not False:
        return None
    try:
        if Path(str(payload.get("workspace") or "")).resolve() != Path(workspace_root).resolve():
            return None
        updated = float(payload.get("updated_at") or 0.0)
    except (OSError, TypeError, ValueError):
        return None
    if updated < float(since or 0.0):
        return None
    try:
        code = int(payload.get("exit_code") if payload.get("exit_code") is not None else 1)
    except (TypeError, ValueError):
        code = 1
    return code, str(payload.get("command") or "checks"), str(payload.get("output") or "")


def next_verify_action(
    *,
    exit_code: int,
    retries_used: int,
    max_retries: int,
    signature: str,
    last_signature: str,
) -> tuple[str, str]:
    """Decide the loop step: ``pass`` / ``retry`` / ``stop`` (+ reason)."""
    if exit_code == 0:
        return "pass", ""
    if retries_used >= max_retries:
        return "stop", f"auto-verify stopped after {max_retries} fix attempt(s)"
    if signature and last_signature and signature == last_signature:
        return "stop", "auto-verify stopped: identical failures repeated"
    return "retry", ""
