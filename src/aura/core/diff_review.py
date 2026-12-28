"""Pure diff-review state used by inline edit and multi-file change review."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aura.ui.widgets.diff_view import Hunk, apply_hunks, diff_hunks


@dataclass(frozen=True)
class DiffSummary:
    path: str
    added: int
    removed: int
    modified: int
    hunks: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "added": self.added,
            "removed": self.removed,
            "modified": self.modified,
            "hunks": self.hunks,
        }

    def label(self) -> str:
        parts = []
        if self.added:
            parts.append(f"+{self.added}")
        if self.removed:
            parts.append(f"-{self.removed}")
        if self.modified and not parts:
            parts.append(f"~{self.modified}")
        return " ".join(parts) or "no changes"


def summarize_hunks(path: str, hunks: list[Hunk]) -> DiffSummary:
    added = 0
    removed = 0
    modified = 0
    real_hunks = 0
    for hunk in hunks:
        if not hunk.lines:
            continue
        real_hunks += 1
        adds = sum(1 for kind, _ in hunk.lines if kind == "add")
        dels = sum(1 for kind, _ in hunk.lines if kind == "del")
        added += adds
        removed += dels
        modified += min(adds, dels)
    return DiffSummary(
        path=path,
        added=added,
        removed=removed,
        modified=modified,
        hunks=real_hunks,
    )


@dataclass
class DiffReviewSession:
    """Hunk-level review state for one proposed replacement."""

    original: str
    proposed: str
    path: str = ""
    context_lines: int = 3
    change_type: str = "modified"
    accepted: set[int] = field(default_factory=set)
    hunks: list[Hunk] = field(init=False)
    _initialized: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self.hunks = diff_hunks(self.original, self.proposed, context=self.context_lines)
        if not self._initialized:
            self.accepted = {index for index, hunk in enumerate(self.hunks) if hunk.lines}
            self._initialized = True

    @property
    def reviewable_hunks(self) -> list[tuple[int, Hunk]]:
        return [(index, hunk) for index, hunk in enumerate(self.hunks) if hunk.lines]

    def summary(self) -> DiffSummary:
        return summarize_hunks(self.path, self.hunks)

    def accept_hunk(self, index: int) -> None:
        if 0 <= index < len(self.hunks) and self.hunks[index].lines:
            self.accepted.add(index)

    def reject_hunk(self, index: int) -> None:
        self.accepted.discard(index)

    def set_hunk(self, index: int, accepted: bool) -> None:
        if accepted:
            self.accept_hunk(index)
        else:
            self.reject_hunk(index)

    def accept_all(self) -> None:
        self.accepted = {index for index, hunk in enumerate(self.hunks) if hunk.lines}

    def reject_all(self) -> None:
        self.accepted.clear()

    def restore_original(self) -> str:
        self.accepted.clear()
        return self.original

    def is_accepted_all(self) -> bool:
        return bool(self.reviewable_hunks) and self.accepted == {
            index for index, _ in self.reviewable_hunks
        }

    def result_text(self) -> str:
        if self.is_accepted_all():
            return self.proposed
        if not self.accepted:
            return self.original
        return apply_hunks(self.original, self.hunks, self.accepted)

    def chunks_return_original(self) -> bool:
        return not self.accepted

    def has_changes(self) -> bool:
        return bool(self.reviewable_hunks) and self.original != self.proposed


@dataclass
class MultiFileReview:
    """File-level and hunk-level decisions across an agent task."""

    files: list[DiffReviewSession] = field(default_factory=list)

    def add_file(
        self,
        path: str,
        original: str,
        proposed: str,
        *,
        change_type: str = "modified",
    ) -> DiffReviewSession:
        session = DiffReviewSession(
            original=original, proposed=proposed, path=path, change_type=change_type
        )
        self.files.append(session)
        return session

    def summaries(self) -> list[DiffSummary]:
        return [session.summary() for session in self.files]

    def file(self, path: str) -> DiffReviewSession | None:
        normalized = path.replace("\\", "/")
        for session in self.files:
            if session.path.replace("\\", "/") == normalized:
                return session
        return None

    def accept_file(self, path: str) -> bool:
        session = self.file(path)
        if session is None:
            return False
        session.accept_all()
        return True

    def reject_file(self, path: str) -> bool:
        session = self.file(path)
        if session is None:
            return False
        session.reject_all()
        return True

    def accept_all_files(self) -> None:
        for session in self.files:
            session.accept_all()

    def reject_all_files(self) -> None:
        for session in self.files:
            session.reject_all()

    def results(self) -> list[tuple[str, str]]:
        return [(session.path, session.result_text()) for session in self.files]
