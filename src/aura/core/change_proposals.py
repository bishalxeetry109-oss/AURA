"""Structured agent change proposals, lifecycle, and application boundary.

Stage 06.1 establishes the lifecycle and approval gate. Stage 06.2 upgrades the
application boundary into a journaled, user-authorized file application,
verification, and rollback service.
"""
from __future__ import annotations

import difflib
import hashlib
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from aura.core.agent_capabilities import (
    MODEL_ACTOR,
    USER_ACTOR,
    AgentCapability,
    AgentPermissionModel,
)
from aura.services.agent_coordinator import FileLockConflict


class ProposalError(RuntimeError):
    """Base error for controlled change proposals."""


class ProposalNotFound(ProposalError):
    pass


class InvalidProposalTransition(ProposalError):
    pass


class ProposalPermissionDenied(ProposalError):
    pass


class StaleProposalError(ProposalError):
    pass


class ProposalExpiredError(ProposalError):
    pass


class WorkspaceMismatchError(ProposalError):
    pass


class ProposalPathError(ProposalError):
    pass


class ProtectedFileError(ProposalPathError):
    pass


class ProposalConflictError(ProposalError):
    pass


class ProposalServiceClosed(ProposalError):
    pass


class ProposalState(StrEnum):
    DRAFT = "draft"
    READY_FOR_REVIEW = "ready_for_review"
    REVIEWED = "reviewed"
    APPROVED = "approved"
    APPLIED = "applied"
    VERIFIED = "verified"
    ROLLED_BACK = "rolled_back"
    REJECTED = "rejected"
    EXPIRED = "expired"
    INVALIDATED = "invalidated"
    FAILED = "failed"


TRANSITIONS: dict[ProposalState, set[ProposalState]] = {
    ProposalState.DRAFT: {
        ProposalState.READY_FOR_REVIEW,
        ProposalState.INVALIDATED,
        ProposalState.FAILED,
    },
    ProposalState.READY_FOR_REVIEW: {
        ProposalState.REVIEWED,
        ProposalState.REJECTED,
        ProposalState.EXPIRED,
        ProposalState.INVALIDATED,
        ProposalState.FAILED,
    },
    ProposalState.REVIEWED: {
        ProposalState.APPROVED,
        ProposalState.REJECTED,
        ProposalState.EXPIRED,
        ProposalState.INVALIDATED,
        ProposalState.FAILED,
    },
    ProposalState.APPROVED: {
        ProposalState.APPLIED,
        ProposalState.EXPIRED,
        ProposalState.INVALIDATED,
        ProposalState.FAILED,
    },
    ProposalState.APPLIED: {
        ProposalState.VERIFIED,
        ProposalState.FAILED,
        ProposalState.ROLLED_BACK,
    },
    ProposalState.VERIFIED: {ProposalState.ROLLED_BACK},
    ProposalState.ROLLED_BACK: set(),
    ProposalState.REJECTED: set(),
    ProposalState.EXPIRED: set(),
    ProposalState.INVALIDATED: set(),
    ProposalState.FAILED: {ProposalState.ROLLED_BACK},
}

TERMINAL_STATES = {
    ProposalState.VERIFIED,
    ProposalState.ROLLED_BACK,
    ProposalState.REJECTED,
    ProposalState.EXPIRED,
    ProposalState.INVALIDATED,
    ProposalState.FAILED,
}

_PROTECTED_PREFIXES = (
    ".git",
    ".kilocode",
    ".vscode",
    ".idea",
    ".ssh",
    ".aws",
)


@dataclass
class ChangeProposal:
    proposal_id: str
    task_id: str
    workspace_id: str
    workspace_root: str
    file_path: str
    original_hash: str
    original_content: str
    proposed_content: str
    patch: str
    changed_ranges: list[dict[str, Any]]
    summary: str
    instruction: str
    created_at: float
    expires_at: float
    state: ProposalState = ProposalState.DRAFT
    invalidation_reason: str = ""
    review_status: str = "pending"
    approval_status: str = "not_approved"
    application_status: str = "not_applied"
    verification_status: str = "not_verified"
    application_requested: bool = False
    application_id: str = ""
    backup_id: str = ""
    applied_hash: str = ""
    application_time: float = 0.0
    verified_at: float = 0.0
    verification_details: str = ""
    project_checks_status: str = "not_run"
    rollback_status: str = "not_rolled_back"
    rolled_back_at: float = 0.0
    last_error: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        """Metadata only; never includes file contents."""
        return {
            "proposal_id": self.proposal_id,
            "task_id": self.task_id,
            "workspace_id": self.workspace_id,
            "file_path": self.file_path,
            "original_hash": self.original_hash,
            "proposed_hash": self.proposed_hash,
            "summary": self.summary,
            "changed_ranges": list(self.changed_ranges),
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "state": self.state.value,
            "invalidation_reason": self.invalidation_reason,
            "review_status": self.review_status,
            "approval_status": self.approval_status,
            "application_status": self.application_status,
            "verification_status": self.verification_status,
            "application_id": self.application_id,
            "backup_id": self.backup_id,
            "applied_hash": self.applied_hash,
            "application_time": self.application_time,
            "verified_at": self.verified_at,
            "verification_details": self.verification_details,
            "project_checks_status": self.project_checks_status,
            "rollback_status": self.rollback_status,
            "rolled_back_at": self.rolled_back_at,
            "last_error": self.last_error,
        }

    @property
    def relative_path(self) -> str:
        return self.file_path

    @property
    def proposed_hash(self) -> str:
        return _sha256_text(self.proposed_content)

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    def is_expired(self, now: float | None = None) -> bool:
        return (now if now is not None else time.time()) > self.expires_at


@dataclass(frozen=True)
class ApplicationDecision:
    proposal_id: str
    allowed: bool
    reason: str
    wrote_file: bool = False
    application_id: str = ""
    backup_id: str = ""
    status: str = ""


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(_normalize_newlines(text).encode("utf-8")).hexdigest()


def _sha256_path(path: Path) -> str:
    return _sha256_text(path.read_text(encoding="utf-8", errors="replace"))


def _unified_diff(old: str, new: str, path: str) -> str:
    return "\n".join(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile=f"{path} (original)",
            tofile=f"{path} (proposed)",
            lineterm="",
        )
    )


def changed_line_ranges(old: str, new: str) -> list[dict[str, Any]]:
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    ranges: list[dict[str, Any]] = []
    for tag, i1, i2, _j1, _j2 in difflib.SequenceMatcher(
        a=old_lines, b=new_lines
    ).get_opcodes():
        if tag == "equal":
            continue
        start = i1 + 1
        end = max(i2, i1 + 1)
        ranges.append({"type": tag, "start_line": start, "end_line": end})
    return ranges


def _is_protected(relative_path: str) -> bool:
    from aura.core.project_index import _is_secret

    parts = Path(relative_path).parts
    if any(part in _PROTECTED_PREFIXES for part in parts):
        return True
    if parts and _is_secret(parts[-1]):
        return True
    return any(_is_secret(part) for part in parts)


def resolve_proposal_path(workspace_root: Path | str, relative_path: str) -> Path:
    raw = str(relative_path or "").strip()
    if not raw:
        raise ProposalPathError("Proposal path is required")
    candidate = Path(raw)
    if candidate.is_absolute():
        raise ProposalPathError("Proposal path must be workspace-relative")
    root = Path(workspace_root).resolve()
    try:
        resolved = (root / candidate).resolve()
        rel = resolved.relative_to(root).as_posix()
    except (OSError, ValueError) as exc:
        raise ProposalPathError("Proposal path is outside the active workspace") from exc
    if rel in {"", "."}:
        raise ProposalPathError("Proposal path must target a file")
    if _is_protected(rel):
        raise ProtectedFileError(f"Proposal target is protected: {rel}")
    return resolved


class ChangeProposalService:
    """In-memory proposal registry and lifecycle authority."""

    def __init__(
        self,
        *,
        coordinator: Any | None = None,
        permissions: AgentPermissionModel | None = None,
        storage: Any | None = None,
        clock: Callable[[], float] | None = None,
        default_ttl_seconds: float = 1800.0,
        application_root: Path | str | None = None,
        application_progress: Callable[..., Any] | None = None,
    ) -> None:
        self.coordinator = coordinator
        self.permissions = permissions or AgentPermissionModel()
        self.storage = storage
        self.clock = clock or time.time
        self.default_ttl_seconds = max(0.0, float(default_ttl_seconds))
        self._proposals: dict[str, ChangeProposal] = {}
        self._closed = False
        self._lock = threading.RLock()
        self.audit_events: list[dict[str, Any]] = []
        self.application_boundary = ApplicationBoundary(
            self,
            application_root=application_root,
            progress_callback=application_progress,
        )

    @property
    def closed(self) -> bool:
        return self._closed

    def get(self, proposal_id: str) -> ChangeProposal | None:
        with self._lock:
            return self._proposals.get(str(proposal_id))

    def list_all(self) -> list[ChangeProposal]:
        with self._lock:
            return list(self._proposals.values())

    def _audit(
        self,
        event: str,
        proposal: ChangeProposal | None = None,
        *,
        reason: str = "",
        allowed: bool | None = None,
        metadata: dict[str, Any] | None = None,
        proposal_id: str | None = None,
        workspace_id: str | None = None,
        file_path: str | None = None,
    ) -> dict[str, Any]:
        row = {
            "event": event,
            "time": self.clock(),
            "proposal_id": proposal.proposal_id if proposal else (proposal_id or ""),
            "workspace_id": proposal.workspace_id if proposal else (workspace_id or ""),
            "file_path": proposal.file_path if proposal else (file_path or ""),
            "state": proposal.state.value if proposal else "",
            "reason": reason,
        }
        if allowed is not None:
            row["allowed"] = bool(allowed)
        if metadata:
            for key, value in metadata.items():
                if key not in {"reason"}:
                    row[str(key)] = value
        self.audit_events.append(row)
        if self.storage is not None:
            try:
                args = {
                    "proposal_id": row["proposal_id"],
                    "workspace_id": row["workspace_id"],
                    "file_path": row["file_path"],
                    "state": row["state"],
                    "reason": row["reason"],
                }
                for key in (
                    "application_id",
                    "backup_id",
                    "original_hash",
                    "proposed_hash",
                    "applied_hash",
                    "verification_status",
                    "rollback_status",
                    "phase",
                ):
                    if key in row:
                        args[key] = row[key]
                self.storage.log_audit(
                    "change-proposals",
                    event,
                    args,
                    {"allowed": row.get("allowed")},
                    approved=bool(allowed),
                )
            except Exception:
                pass
        return row

    def _require_open(self) -> None:
        if self._closed:
            raise ProposalServiceClosed("Change proposal service is closed")

    def _transition(
        self,
        proposal: ChangeProposal,
        target: ProposalState,
        *,
        reason: str = "",
    ) -> None:
        allowed = TRANSITIONS.get(proposal.state, set())
        if target not in allowed:
            self._audit(
                "proposal_transition_denied",
                proposal,
                reason=f"{proposal.state.value} -> {target.value}: {reason}",
                allowed=False,
            )
            raise InvalidProposalTransition(
                f"Invalid proposal transition: {proposal.state.value} -> {target.value}"
            )
        proposal.state = target

    def _release_locks(self, proposal: ChangeProposal) -> None:
        if self.coordinator is None:
            return
        try:
            actual = Path(proposal.workspace_root) / proposal.file_path
            self.coordinator.unlock_files(proposal.proposal_id, [str(actual)])
        except Exception:
            pass

    def _lock_path(self, proposal: ChangeProposal) -> None:
        if self.coordinator is None:
            return
        actual = str(Path(proposal.workspace_root) / proposal.file_path)
        try:
            self.coordinator.lock_files(proposal.proposal_id, [actual], cwd=proposal.workspace_root)
        except FileLockConflict as exc:
            raise ProposalConflictError(
                f"Another proposal or agent task already owns {proposal.file_path}"
            ) from exc

    def _invalidate_locked(self, proposal: ChangeProposal, reason: str) -> None:
        if proposal.terminal:
            return
        self._transition(proposal, ProposalState.INVALIDATED, reason=reason)
        proposal.invalidation_reason = reason
        self._release_locks(proposal)
        self._audit("proposal_invalidated", proposal, reason=reason, allowed=False)

    def _ensure_workspace(self, proposal: ChangeProposal, workspace_root: Path | str | None) -> None:
        if workspace_root is None:
            return
        current = str(Path(workspace_root).resolve())
        if current != proposal.workspace_id:
            if proposal.state in {
                ProposalState.DRAFT,
                ProposalState.READY_FOR_REVIEW,
                ProposalState.REVIEWED,
                ProposalState.APPROVED,
            }:
                self._invalidate_locked(
                    proposal, "workspace changed while proposal was pending"
                )
            raise WorkspaceMismatchError("Proposal belongs to a different workspace")

    def _ensure_fresh(self, proposal: ChangeProposal) -> None:
        if proposal.is_expired(self.clock()):
            if not proposal.terminal:
                self._transition(proposal, ProposalState.EXPIRED, reason="proposal expired")
                self._release_locks(proposal)
                self._audit("proposal_expired", proposal, reason="proposal expired", allowed=False)
            raise ProposalExpiredError("Proposal has expired")

    def _ensure_target_unchanged(self, proposal: ChangeProposal) -> None:
        path = Path(proposal.workspace_root) / proposal.file_path
        if not path.is_file():
            self._invalidate_locked(proposal, "target file is missing")
            self._audit(
                "stale_proposal_rejected", proposal, reason="target file is missing", allowed=False
            )
            raise StaleProposalError("Target file is missing")
        if _sha256_path(path) != proposal.original_hash:
            self._invalidate_locked(proposal, "target file changed after proposal creation")
            self._audit(
                "stale_proposal_rejected",
                proposal,
                reason="target file changed after proposal creation",
                allowed=False,
            )
            raise StaleProposalError("Target file changed after proposal creation")

    def create_proposal(
        self,
        workspace_root: Path | str,
        file_path: str,
        original_content: str,
        proposed_content: str,
        *,
        summary: str = "",
        instruction: str = "",
        task_id: str = "",
        ttl_seconds: float | None = None,
    ) -> ChangeProposal:
        self._require_open()
        root = Path(workspace_root).resolve()
        path = resolve_proposal_path(root, file_path)
        relative = path.relative_to(root).as_posix()
        now = self.clock()
        ttl = self.default_ttl_seconds if ttl_seconds is None else max(0.0, float(ttl_seconds))
        proposal = ChangeProposal(
            proposal_id=f"prop_{uuid.uuid4().hex[:12]}",
            task_id=str(task_id or ""),
            workspace_id=str(root),
            workspace_root=str(root),
            file_path=relative,
            original_hash=_sha256_text(original_content),
            original_content=original_content,
            proposed_content=proposed_content,
            patch=_unified_diff(original_content, proposed_content, relative),
            changed_ranges=changed_line_ranges(original_content, proposed_content),
            summary=str(summary or f"Proposed change to {relative}"),
            instruction=str(instruction or ""),
            created_at=now,
            expires_at=now + ttl,
        )
        if not path.is_file() or _sha256_path(path) != proposal.original_hash:
            with self._lock:
                self._proposals[proposal.proposal_id] = proposal
            self._audit("proposal_created", proposal, reason="created")
            self._invalidate_locked(proposal, "target file did not match the proposal original")
            raise StaleProposalError("Target file changed before proposal was created")
        self._lock_path(proposal)
        with self._lock:
            self._proposals[proposal.proposal_id] = proposal
        self._audit("proposal_created", proposal, reason="created")
        self._transition(proposal, ProposalState.READY_FOR_REVIEW, reason="ready for user review")
        proposal.review_status = "pending"
        self._audit("proposal_ready", proposal, reason="ready for review")
        return proposal

    def review(
        self,
        proposal_id: str,
        *,
        actor: str = USER_ACTOR,
        workspace_root: Path | str | None = None,
    ) -> ChangeProposal:
        self._require_open()
        with self._lock:
            proposal = self._require(proposal_id)
            self._ensure_workspace(proposal, workspace_root)
            self._ensure_fresh(proposal)
            self._ensure_target_unchanged(proposal)
            self._transition(proposal, ProposalState.REVIEWED, reason="user reviewed proposal")
            proposal.review_status = "reviewed"
            self._audit("proposal_reviewed", proposal, reason=f"reviewed by {actor}")
            return proposal

    def approve(
        self,
        proposal_id: str,
        *,
        actor: str = MODEL_ACTOR,
        workspace_root: Path | str | None = None,
    ) -> ChangeProposal:
        self._require_open()
        with self._lock:
            proposal = self._require(proposal_id)
            if actor != USER_ACTOR:
                self._audit(
                    "proposal_approval_denied",
                    proposal,
                    reason="approval requires explicit user action",
                    allowed=False,
                )
                raise ProposalPermissionDenied("Only an explicit user action may approve a proposal")
            if proposal.state is not ProposalState.REVIEWED:
                self._audit(
                    "proposal_approval_denied",
                    proposal,
                    reason=f"proposal must be reviewed first (state={proposal.state.value})",
                    allowed=False,
                )
                raise InvalidProposalTransition("Proposal must be reviewed before approval")
            if not self.permissions.can_execute(
                AgentCapability.APPROVE_CHANGE,
                actor=actor,
                proposal_state=proposal.state.value,
            ):
                self._audit(
                    "proposal_approval_denied",
                    proposal,
                    reason="approval capability is not permitted",
                    allowed=False,
                )
                raise ProposalPermissionDenied("Approval is not permitted")
            self._ensure_workspace(proposal, workspace_root)
            self._ensure_fresh(proposal)
            self._ensure_target_unchanged(proposal)
            self._transition(proposal, ProposalState.APPROVED, reason="explicit user approval")
            proposal.approval_status = "approved"
            self._audit("proposal_approved", proposal, reason="explicit user approval", allowed=True)
            self._audit("application_approved", proposal, reason="explicit user approval", allowed=True)
            return proposal

    def reject(self, proposal_id: str, *, actor: str = USER_ACTOR, reason: str = "") -> ChangeProposal:
        self._require_open()
        with self._lock:
            proposal = self._require(proposal_id)
            if proposal.state not in {ProposalState.READY_FOR_REVIEW, ProposalState.REVIEWED}:
                raise InvalidProposalTransition(
                    f"Only ready or reviewed proposals can be rejected (state={proposal.state.value})"
                )
            self._transition(proposal, ProposalState.REJECTED, reason=reason or "rejected")
            proposal.review_status = "rejected"
            self._release_locks(proposal)
            self._audit("proposal_rejected", proposal, reason=reason or f"rejected by {actor}")
            return proposal

    def invalidate(self, proposal_id: str, reason: str) -> ChangeProposal:
        self._require_open()
        with self._lock:
            proposal = self._require(proposal_id)
            self._invalidate_locked(proposal, reason)
            return proposal

    def validate_current(self, proposal_id: str) -> tuple[bool, str]:
        with self._lock:
            proposal = self._require(proposal_id)
            if proposal.terminal:
                return False, proposal.invalidation_reason or f"state={proposal.state.value}"
            if proposal.is_expired(self.clock()):
                try:
                    self._ensure_fresh(proposal)
                except ProposalExpiredError:
                    pass
                return False, "proposal expired"
            try:
                self._ensure_target_unchanged(proposal)
            except StaleProposalError as exc:
                return False, str(exc)
            return True, ""

    def request_application(
        self,
        proposal_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
        dirty_buffer_checker: Callable[[str], bool] | None = None,
    ) -> ApplicationDecision:
        return self.application_boundary.request_application(
            proposal_id,
            workspace_root=workspace_root,
            actor=actor,
            dirty_buffer_checker=dirty_buffer_checker,
        )

    def verify_application(
        self,
        proposal_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> ApplicationDecision:
        return self.application_boundary.verify(
            proposal_id, workspace_root=workspace_root, actor=actor
        )

    def rollback_application(
        self,
        proposal_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> ApplicationDecision:
        return self.application_boundary.rollback(
            proposal_id, workspace_root=workspace_root, actor=actor
        )

    def recover_unfinished_applications(self) -> list[Any]:
        return self.application_boundary.recover_unfinished()

    def _require(self, proposal_id: str) -> ChangeProposal:
        proposal = self._proposals.get(str(proposal_id))
        if proposal is None:
            raise ProposalNotFound(f"Unknown proposal: {proposal_id}")
        return proposal

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self.application_boundary.close()
            for proposal in self._proposals.values():
                self._release_locks(proposal)
            self._closed = True


class ApplicationBoundary:
    """Authorization facade over the journaled file application service."""

    def __init__(
        self,
        service: ChangeProposalService,
        *,
        application_root: Path | str | None = None,
        progress_callback: Callable[..., Any] | None = None,
    ) -> None:
        from aura.core.file_application import FileApplicationService

        self._service = service
        self._closed = False
        self.file_application = FileApplicationService(
            service,
            application_root=application_root,
            progress_callback=progress_callback,
        )

    @property
    def closed(self) -> bool:
        return self._closed or self.file_application.closed

    @property
    def store(self):
        return self.file_application.store

    def cancel(self) -> None:
        self._closed = True
        self.file_application.close()

    def close(self) -> None:
        self.cancel()

    def cancel_application(self, proposal_id: str) -> None:
        self.file_application.cancel_application(proposal_id)

    def request_application(
        self,
        proposal_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
        dirty_buffer_checker: Callable[[str], bool] | None = None,
    ) -> ApplicationDecision:
        return self.file_application.apply(
            proposal_id,
            workspace_root=workspace_root,
            actor=actor,
            dirty_buffer_checker=dirty_buffer_checker,
        )

    def verify(
        self,
        proposal_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> ApplicationDecision:
        return self.file_application.verify(
            proposal_id, workspace_root=workspace_root, actor=actor
        )

    def rollback(
        self,
        proposal_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> ApplicationDecision:
        return self.file_application.rollback(
            proposal_id, workspace_root=workspace_root, actor=actor
        )

    def recover_unfinished(self) -> list[Any]:
        return self.file_application.recover_unfinished()
