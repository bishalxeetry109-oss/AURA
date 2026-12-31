"""Git gutter markers (added/modified/deleted lines) for the editor."""
from __future__ import annotations

import difflib
from pathlib import Path


def markers_for_text(original: str, current: str) -> dict[int, str]:
    """Map 1-based current line numbers to `added`, `modified` or `deleted`."""
    old_lines = original.replace("\r\n", "\n").splitlines()
    new_lines = current.replace("\r\n", "\n").splitlines()
    markers: dict[int, str] = {}
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "insert":
            for index in range(new_start, new_end):
                markers[index + 1] = "added"
        elif tag == "delete":
            line = min(max(new_start, 0) + 1, max(1, len(new_lines)))
            markers[line] = "deleted"
        elif tag == "replace":
            for index in range(new_start, new_end):
                markers[index + 1] = "modified"
            if (old_end - old_start) > (new_end - new_start):
                line = min(max(new_end, 1), max(1, len(new_lines)))
                markers.setdefault(line, "deleted")
    return markers


def git_original_for_file(path: str, workspace_root: str = "") -> tuple[bool, str]:
    """Return `(inside_git_repo, HEAD text for path)`.

    A file that is inside a repo but not in HEAD (new/untracked) yields
    `(True, "")`, which marks its current lines as added.
    """
    from aura.integrations.git import GitAdapter

    target = Path(path)
    root = Path(workspace_root) if workspace_root else target.parent
    adapter = GitAdapter(root)
    if not adapter.is_repo():
        return False, ""
    repo = adapter.repo_root()
    if not repo:
        return False, ""
    try:
        rel = target.resolve().relative_to(Path(repo).resolve()).as_posix()
    except (ValueError, OSError):
        return False, ""
    return True, adapter.file_at_rev(rel, "HEAD")
