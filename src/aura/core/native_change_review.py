"""Review native Kilo ACP file modifications before they reach disk.

Kilo's native ``write``/``edit`` tools are applied by Kilo itself once an ACP
``session/request_permission`` request is allowed. Kilo 7.8.40 includes the
full proposed content in that request (``toolCall.content`` diff entries and a
``rawInput.filediff`` patch), so KALI can present a file-level review and
refuse targets outside the active workspace before answering the prompt.

Only the payload Kilo actually sends is used: nothing is fabricated when the
request carries no proposed content.
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aura.core.permissions import kilo_command_text

FILE_TOOL_KINDS = {"edit", "write", "delete", "move"}
FILE_TOOL_NAMES = {"write", "edit", "multiedit", "patch", "apply_patch"}


@dataclass(frozen=True)
class NativeFileChange:
    """One proposed file change carried by an ACP permission request."""

    path: str
    absolute_path: str
    operation: str
    old_text: str
    new_text: str
    additions: int
    deletions: int
    patch: str
    inside_workspace: bool
    reason: str = ""


@dataclass(frozen=True)
class NativeChangeReview:
    """Review of one native Kilo permission request."""

    changes: tuple[NativeFileChange, ...] = ()
    command: str = ""
    operation: str = ""
    reason: str = ""

    @property
    def reviewable(self) -> bool:
        return bool(self.changes)

    @property
    def outside_workspace(self) -> tuple[NativeFileChange, ...]:
        return tuple(item for item in self.changes if not item.inside_workspace)

    @property
    def has_outside_workspace(self) -> bool:
        return bool(self.outside_workspace)

    @property
    def summary(self) -> str:
        if self.changes:
            return "; ".join(
                f"{item.operation} {item.path} (+{item.additions}/-{item.deletions})"
                for item in self.changes
            )
        if self.command:
            return f"run {self.command}"
        return self.reason or self.operation or "Kilo tool action"


def _diff_entries(tool_call: dict[str, Any]) -> list[dict[str, str]]:
    """Return the proposed diffs Kilo attached to a permission request."""
    entries: list[dict[str, str]] = []

    content = tool_call.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict) or item.get("type") != "diff":
                continue
            path = str(item.get("path") or "").strip()
            old_text = item.get("oldText")
            new_text = item.get("newText")
            if not path or not isinstance(old_text, str) or not isinstance(new_text, str):
                continue
            entries.append(
                {"path": path, "old": old_text, "new": new_text, "source": "content"}
            )
    if entries:
        return entries

    raw = tool_call.get("rawInput")
    if isinstance(raw, dict):
        filediff = raw.get("filediff")
        if isinstance(filediff, dict):
            path = str(filediff.get("file") or raw.get("filepath") or "").strip()
            old_text = filediff.get("oldText")
            new_text = filediff.get("newText")
            if path and isinstance(old_text, str) and isinstance(new_text, str):
                entries.append(
                    {"path": path, "old": old_text, "new": new_text, "source": "filediff"}
                )
    return entries


def _resolve_target(workspace_root: Path | str | None, raw_path: str) -> tuple[Path | None, bool, str]:
    if not raw_path:
        return None, False, "the request carries no target path"
    if workspace_root is None or str(workspace_root).strip() == "":
        return Path(raw_path), False, "no active workspace"
    root = Path(workspace_root).resolve()
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        resolved = candidate.resolve()
    except OSError:
        return candidate, False, "the target path could not be resolved"
    if resolved == root:
        return resolved, False, "the target is the workspace folder itself"
    try:
        resolved.relative_to(root)
    except ValueError:
        return resolved, False, "the target is outside the active workspace"
    return resolved, True, ""


def _line_counts(old_text: str, new_text: str) -> tuple[int, int]:
    additions = 0
    deletions = 0
    for line in difflib.unified_diff(
        old_text.splitlines(), new_text.splitlines(), lineterm=""
    ):
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            additions += 1
        elif line.startswith("-"):
            deletions += 1
    return additions, deletions


def _unified_patch(relative: str, old_text: str, new_text: str) -> str:
    return "".join(
        difflib.unified_diff(
            old_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=f"a/{relative}",
            tofile=f"b/{relative}",
        )
    )


def _operation(old_text: str, new_text: str) -> str:
    if not old_text and new_text:
        return "create"
    if old_text and not new_text:
        return "delete"
    return "modify"


def review_permission_request(
    tool_call: dict[str, Any] | None,
    workspace_root: Path | str | None,
) -> NativeChangeReview:
    """Classify an ACP permission request as a reviewable file change, a
    command, or something KALI cannot review from the payload alone."""
    if not isinstance(tool_call, dict):
        return NativeChangeReview(reason="the permission request has no tool payload")

    kind = str(tool_call.get("kind") or "").lower()
    name = str(tool_call.get("name") or "").lower()
    command = kilo_command_text(tool_call)
    operation = kind or name or "kilo_tool"

    entries = _diff_entries(tool_call)
    if not entries:
        reason = (
            "Kilo did not include proposed file content with this request"
            if kind in FILE_TOOL_KINDS or name in FILE_TOOL_NAMES
            else ("shell command" if command else "no proposed file content")
        )
        return NativeChangeReview(command=command, operation=operation, reason=reason)

    root = Path(workspace_root) if workspace_root else None
    changes: list[NativeFileChange] = []
    for entry in entries:
        resolved, inside, problem = _resolve_target(workspace_root, entry["path"])
        absolute = str(resolved) if resolved is not None else entry["path"]
        if inside and resolved is not None and root is not None:
            relative = resolved.relative_to(Path(workspace_root).resolve()).as_posix()
        else:
            relative = entry["path"]
        additions, deletions = _line_counts(entry["old"], entry["new"])
        changes.append(
            NativeFileChange(
                path=relative,
                absolute_path=absolute,
                operation=_operation(entry["old"], entry["new"]),
                old_text=entry["old"],
                new_text=entry["new"],
                additions=additions,
                deletions=deletions,
                patch=_unified_patch(relative, entry["old"], entry["new"]),
                inside_workspace=inside,
                reason=problem,
            )
        )
    return NativeChangeReview(changes=tuple(changes), command=command, operation=operation)


def stale_changes(review: NativeChangeReview, workspace_root: Path | str | None) -> list[str]:
    """Files whose on-disk content no longer matches the reviewed proposal."""
    if workspace_root is None:
        return []
    stale: list[str] = []
    for change in review.changes:
        if not change.inside_workspace:
            continue
        target = Path(workspace_root).resolve() / change.path
        try:
            current = target.read_text(encoding="utf-8") if target.exists() else ""
        except OSError:
            stale.append(change.path)
            continue
        if change.operation == "create":
            if target.exists():
                stale.append(change.path)
        elif current.replace("\r\n", "\n") != change.old_text.replace("\r\n", "\n"):
            stale.append(change.path)
    return stale


def create_native_change_set(
    service: Any,
    review: NativeChangeReview,
    *,
    workspace_root: Path | str | None,
    task_id: str = "",
    summary: str = "",
) -> str:
    """Record a reviewable native change as a ChangeSet for review.

    Returns the change-set id, or an empty string when the change cannot be
    recorded (no service, no proposed content, or a target that fails the
    ChangeSet path/staleness validation).
    """
    if service is None or workspace_root is None or not review.reviewable:
        return ""
    if review.has_outside_workspace:
        return ""
    files = [
        {
            "file_path": change.path,
            "operation": change.operation,
            "original_content": change.old_text,
            "proposed_content": change.new_text,
            "summary": f"Kilo native {change.operation} of {change.path}",
        }
        for change in review.changes
    ]
    try:
        change_set = service.create_change_set(
            workspace_root,
            files,
            task_id=task_id,
            summary=summary or f"Native Kilo change: {review.summary}",
            instruction="Reviewed before Kilo applies the native file change",
        )
    except Exception:
        return ""
    return str(getattr(change_set, "change_set_id", "") or "")


def approve_native_change_set(
    service: Any, change_set_id: str, *, workspace_root: Path | str | None
) -> bool:
    """Mark a recorded native change reviewed and approved by the user."""
    if service is None or not change_set_id or workspace_root is None:
        return False
    try:
        service.review_all(change_set_id, actor="user", workspace_root=workspace_root)
        service.approve(change_set_id, actor="user", workspace_root=workspace_root)
        return True
    except Exception:
        return False


def reject_native_change_set(
    service: Any, change_set_id: str, *, reason: str = "Kilo permission rejected"
) -> bool:
    if service is None or not change_set_id:
        return False
    try:
        service.reject(change_set_id, actor="user", reason=reason)
        return True
    except Exception:
        return False
