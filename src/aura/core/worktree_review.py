"""Turn a finished isolated background worktree into change-set entries.

Background agents run in a linked git worktree. Their edits are compared with
the commit the worktree started from, never with the user's live checkout, so
unrelated work in the main workspace is not folded into the proposal.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

MAX_REVIEW_FILE_BYTES = 2_000_000


def _git(root: Path, args: list[str]) -> tuple[int, bytes]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 1, b""
    return proc.returncode, proc.stdout or b""


def current_head(root: str | Path) -> str:
    """Return the current commit SHA for ``root``, or ``""`` on error."""
    code, out = _git(Path(root), ["rev-parse", "HEAD"])
    return out.decode("utf-8", errors="replace").strip() if code == 0 else ""


def _read_text_file(path: Path) -> tuple[bool, str]:
    try:
        raw = path.read_bytes()
    except OSError:
        return False, ""
    if b"\x00" in raw[:8192] or len(raw) > MAX_REVIEW_FILE_BYTES:
        return False, ""
    try:
        return True, raw.decode("utf-8")
    except UnicodeDecodeError:
        return False, ""


def _base_text(worktree: Path, base_ref: str, relative: str) -> tuple[bool, str]:
    code, raw = _git(worktree, ["show", f"{base_ref}:{relative}"])
    if code != 0:
        return False, ""
    if b"\x00" in raw[:8192] or len(raw) > MAX_REVIEW_FILE_BYTES:
        return False, ""
    try:
        return True, raw.decode("utf-8")
    except UnicodeDecodeError:
        return False, ""


def _relative_inside(root: Path, shared: str) -> tuple[Path, str] | None:
    candidate = Path(shared)
    if candidate.is_absolute():
        return None
    try:
        target = (root / candidate).resolve()
        relative = target.relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return None
    return target, relative


def collect_worktree_changes(
    workspace_root: str | Path,
    worktree_root: str | Path,
    base_ref: str = "",
) -> list[dict[str, Any]]:
    """Collect create/replace/delete entries for a background worktree.

    Returns an empty list when the worktree has no reviewable text changes.
    Binary, oversized, ignored, and secret-like files are skipped.
    """
    worktree = Path(worktree_root)
    if not worktree.is_dir():
        return []
    base = str(base_ref or current_head(worktree)).strip()
    if not base:
        return []
    from aura.core.project_index import _is_secret

    statuses: dict[str, str] = {}
    code, raw = _git(worktree, ["diff", "--name-status", "--no-renames", "-z", base])
    if code == 0:
        tokens = raw.split(b"\x00")
        for index in range(0, len(tokens) - 1, 2):
            status = tokens[index].decode("utf-8", errors="replace").strip()
            path = tokens[index + 1].decode("utf-8", errors="replace").strip()
            if status and path:
                statuses[path] = status[:1].upper()
    code, raw = _git(worktree, ["ls-files", "--others", "--exclude-standard", "-z"])
    if code == 0:
        for token in raw.split(b"\x00"):
            path = token.decode("utf-8", errors="replace").strip()
            if path:
                statuses.setdefault(path, "A")

    entries: list[dict[str, Any]] = []
    for raw_path in sorted(statuses):
        status = statuses[raw_path]
        if Path(raw_path).name and _is_secret(Path(raw_path).name):
            continue
        resolved = _relative_inside(worktree, raw_path)
        if resolved is None:
            continue
        target, relative = resolved
        if status == "A":
            ok, proposed = _read_text_file(target)
            if not ok:
                continue
            entries.append(
                {
                    "file_path": relative,
                    "operation": "create",
                    "original_content": "",
                    "proposed_content": proposed,
                    "summary": f"Create {relative} from background agent",
                }
            )
            continue
        if status == "D":
            ok, original = _base_text(worktree, base, relative)
            if not ok:
                continue
            entries.append(
                {
                    "file_path": relative,
                    "operation": "delete",
                    "original_content": original,
                    "proposed_content": "",
                    "summary": f"Delete {relative} from background agent",
                }
            )
            continue
        if status not in {"M", "T"}:
            continue
        ok, original = _base_text(worktree, base, relative)
        ok_new, proposed = _read_text_file(target)
        if not ok or not ok_new:
            continue
        if original == proposed:
            continue
        entries.append(
            {
                "file_path": relative,
                "operation": "replace",
                "original_content": original,
                "proposed_content": proposed,
                "summary": f"Update {relative} from background agent",
            }
        )
    return entries
