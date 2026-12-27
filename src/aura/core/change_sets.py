"""Multi-file change sets with explicit review, approval, and transaction hooks."""
from __future__ import annotations

import copy
import difflib
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from aura.core.agent_capabilities import (
    USER_ACTOR,
    AgentCapability,
    AgentPermissionModel,
)
from aura.core.change_proposals import (
    ChangeProposalService,
    InvalidProposalTransition,
    ProposalError,
    ProposalExpiredError,
    ProposalNotFound,
    ProposalPermissionDenied,
    StaleProposalError,
    WorkspaceMismatchError,
    _sha256_path,
    _sha256_text,
    _unified_diff,
    changed_line_ranges,
)
from aura.core.file_application import (
    ApplicationStore,
    ChangeSetTransactionEngine,
    TransactionDecision,
    TransactionRecoveryResult,
    validate_workspace_destination,
    validate_workspace_target,
)
from aura.services.agent_coordinator import FileLockConflict


class ChangeSetState(StrEnum):
    DRAFT = "draft"
    READY_FOR_REVIEW = "ready_for_review"
    REVIEWED = "reviewed"
    APPROVED = "approved"
    APPLIED = "applied"
    VERIFIED = "verified"
    FAILED = "failed"
    REJECTED = "rejected"
    EXPIRED = "expired"
    INVALIDATED = "invalidated"
    ROLLED_BACK = "rolled_back"
    PARTIAL_FAILURE = "partial_failure"
    MANUAL_RECOVERY_REQUIRED = "manual_recovery_required"


@dataclass
class ChangeSetFile:
    proposal_id: str
    workspace_id: str
    workspace_root: str
    file_path: str
    original_hash: str
    original_content: str
    proposed_content: str
    proposed_hash: str
    patch: str
    changed_ranges: list[dict[str, Any]]
    additions: int
    deletions: int
    summary: str
    instruction: str
    included: bool = True
    review_status: str = "pending"
    validation_status: str = "valid"
    application_status: str = "not_applied"
    verification_status: str = "not_verified"
    plan_id: str = ""
    plan_revision: int = 0
    step_ids: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    operation: str = "modify"

    @property
    def proposed_hash_value(self) -> str:
        return self.proposed_hash

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "workspace_id": self.workspace_id,
            "file_path": self.file_path,
            "original_hash": self.original_hash,
            "proposed_hash": self.proposed_hash,
            "changed_ranges": list(self.changed_ranges),
            "additions": self.additions,
            "deletions": self.deletions,
            "summary": self.summary,
            "included": self.included,
            "review_status": self.review_status,
            "validation_status": self.validation_status,
            "application_status": self.application_status,
            "verification_status": self.verification_status,
            "plan_id": self.plan_id,
            "plan_revision": self.plan_revision,
            "step_ids": list(self.step_ids),
            "evidence": list(self.evidence),
            "operation": self.operation,
        }


@dataclass
class ChangeSet:
    change_set_id: str
    task_id: str
    workspace_id: str
    workspace_root: str
    summary: str
    instruction: str
    created_at: float
    expires_at: float
    state: ChangeSetState = ChangeSetState.READY_FOR_REVIEW
    review_status: str = "pending"
    approval_status: str = "not_approved"
    rejection_reason: str = ""
    transaction_id: str = ""
    application_status: str = "not_applied"
    verification_status: str = "not_verified"
    project_checks_status: str = "not_run"
    rollback_status: str = "not_rolled_back"
    recovery_status: str = ""
    partial_failure: bool = False
    last_error: str = ""
    verification_suggestions: list[str] = field(default_factory=list)
    files: list[ChangeSetFile] = field(default_factory=list)

    @property
    def included_files(self) -> list[ChangeSetFile]:
        return [item for item in self.files if item.included]

    @property
    def total_additions(self) -> int:
        return sum(item.additions for item in self.included_files)

    @property
    def total_deletions(self) -> int:
        return sum(item.deletions for item in self.included_files)

    @property
    def aggregate_diff(self) -> str:
        return "\n".join(item.patch for item in self.included_files if item.patch)

    @property
    def terminal(self) -> bool:
        return self.state in {
            ChangeSetState.VERIFIED,
            ChangeSetState.ROLLED_BACK,
            ChangeSetState.REJECTED,
            ChangeSetState.EXPIRED,
            ChangeSetState.INVALIDATED,
            ChangeSetState.MANUAL_RECOVERY_REQUIRED,
        }

    def is_expired(self, now: float | None = None) -> bool:
        return (now if now is not None else time.time()) > self.expires_at

    def get_file(self, proposal_id: str) -> ChangeSetFile | None:
        for item in self.files:
            if item.proposal_id == proposal_id:
                return item
        return None

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "change_set_id": self.change_set_id,
            "task_id": self.task_id,
            "workspace_id": self.workspace_id,
            "summary": self.summary,
            "instruction": self.instruction,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "state": self.state.value,
            "review_status": self.review_status,
            "approval_status": self.approval_status,
            "rejection_reason": self.rejection_reason,
            "transaction_id": self.transaction_id,
            "application_status": self.application_status,
            "verification_status": self.verification_status,
            "project_checks_status": self.project_checks_status,
            "rollback_status": self.rollback_status,
            "recovery_status": self.recovery_status,
            "partial_failure": self.partial_failure,
            "last_error": self.last_error,
            "verification_suggestions": list(self.verification_suggestions),
            "file_count": len(self.files),
            "included_file_count": len(self.included_files),
            "total_additions": self.total_additions,
            "total_deletions": self.total_deletions,
            "files": [item.to_safe_dict() for item in self.files],
        }


def _line_counts(old: str, new: str) -> tuple[int, int]:
    additions = 0
    deletions = 0
    matcher = difflib.SequenceMatcher(a=old.splitlines(), b=new.splitlines())
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in {"replace", "delete"}:
            deletions += i2 - i1
        if tag in {"replace", "insert"}:
            additions += j2 - j1
    return additions, deletions


class ChangeSetRecoveryClassification(StrEnum):
    RECOVERED_APPLIED = "recovered_applied"
    RECOVERED_COMPLETED = "recovered_completed"
    NEEDS_USER_REVIEW = "needs_user_review"
    NEEDS_REGENERATION = "needs_regeneration"
    STALE_SOURCE = "stale_source"
    STALE_PLAN = "stale_plan"
    STALE_WORKSPACE = "stale_workspace"
    SESSION_INVALIDATED = "session_invalidated"
    TRANSACTION_INCOMPLETE = "transaction_incomplete"
    ROLLBACK_REQUIRED = "rollback_required"
    MANUAL_RECOVERY_REQUIRED = "manual_recovery_required"
    CORRUPT_RECORD = "corrupt_record"


@dataclass
class ChangeSetRecoveryRecord:
    """Bounded durable ChangeSet metadata with no executable file content."""

    change_set_id: str
    task_id: str
    workspace_id: str
    workspace_root: str
    plan_id: str = ""
    plan_revision: int = 0
    step_ids: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    state: str = ChangeSetState.READY_FOR_REVIEW.value
    historical_state: str = ""
    review_status: str = "pending"
    approval_status: str = "not_approved"
    historical_approval_status: str = ""
    rejection_reason: str = ""
    transaction_id: str = ""
    application_status: str = "not_applied"
    verification_status: str = "not_verified"
    rollback_status: str = "not_rolled_back"
    recovery_status: str = ""
    recovery_classification: str = ""
    requires_reapproval: bool = False
    created_at: float = 0.0
    updated_at: float = 0.0
    last_error: str = ""
    user_action: str = ""
    files: list[dict[str, Any]] = field(default_factory=list)

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "change_set_id": self.change_set_id,
            "task_id": self.task_id,
            "workspace_id": self.workspace_id,
            "workspace_root": self.workspace_root,
            "plan_id": self.plan_id,
            "plan_revision": self.plan_revision,
            "step_ids": list(self.step_ids),
            "evidence": list(self.evidence),
            "state": self.state,
            "historical_state": self.historical_state,
            "review_status": self.review_status,
            "approval_status": self.approval_status,
            "historical_approval_status": self.historical_approval_status,
            "rejection_reason": self.rejection_reason,
            "transaction_id": self.transaction_id,
            "application_status": self.application_status,
            "verification_status": self.verification_status,
            "rollback_status": self.rollback_status,
            "recovery_status": self.recovery_status,
            "recovery_classification": self.recovery_classification,
            "requires_reapproval": self.requires_reapproval,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_error": self.last_error,
            "user_action": self.user_action,
            "file_count": len(self.files),
            "files": [
                {
                    "proposal_id": item.get("proposal_id", ""),
                    "file_path": item.get("file_path", ""),
                    "original_hash": item.get("original_hash", ""),
                    "proposed_hash": item.get("proposed_hash", ""),
                    "operation": item.get("operation", "modify"),
                    "included": bool(item.get("included", True)),
                    "review_status": item.get("review_status", ""),
                    "application_status": item.get("application_status", ""),
                    "verification_status": item.get("verification_status", ""),
                    "plan_id": item.get("plan_id", ""),
                    "plan_revision": item.get("plan_revision", 0),
                    "step_ids": list(item.get("step_ids", [])),
                    "evidence": list(item.get("evidence", [])),
                }
                for item in self.files
            ],
        }

    def to_persisted_dict(self) -> dict[str, Any]:
        return {
            "change_set_id": self.change_set_id,
            "task_id": self.task_id,
            "workspace_id": self.workspace_id,
            "workspace_root": self.workspace_root,
            "plan_id": self.plan_id,
            "plan_revision": self.plan_revision,
            "step_ids": list(self.step_ids),
            "evidence": list(self.evidence),
            "state": self.state,
            "historical_state": self.historical_state,
            "review_status": self.review_status,
            "approval_status": self.approval_status,
            "historical_approval_status": self.historical_approval_status,
            "rejection_reason": self.rejection_reason[:500],
            "transaction_id": self.transaction_id,
            "application_status": self.application_status,
            "verification_status": self.verification_status,
            "rollback_status": self.rollback_status,
            "recovery_status": self.recovery_status,
            "recovery_classification": self.recovery_classification,
            "requires_reapproval": self.requires_reapproval,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_error": self.last_error[:500],
            "user_action": self.user_action[:200],
            "files": list(self.files),
        }

    @classmethod
    def from_persisted_dict(cls, raw: dict[str, Any]) -> ChangeSetRecoveryRecord:
        if not isinstance(raw, dict):
            raise ProposalError("Persisted ChangeSet metadata must be an object")
        change_set_id = str(raw.get("change_set_id") or "").strip()
        workspace_root = str(raw.get("workspace_root") or "").strip()
        if not change_set_id or not workspace_root:
            raise ProposalError("Persisted ChangeSet metadata lacks identity")
        workspace_candidate = Path(workspace_root)
        if not workspace_candidate.is_absolute():
            raise ProposalError("Persisted ChangeSet workspace root is not absolute")
        state = str(raw.get("state") or ChangeSetState.READY_FOR_REVIEW.value)
        if state not in {item.value for item in ChangeSetState}:
            raise ProposalError("Persisted ChangeSet state is unknown")
        raw_files = raw.get("files")
        if raw_files is None:
            raw_files = []
        if not isinstance(raw_files, list) or len(raw_files) > 256:
            raise ProposalError("Persisted ChangeSet file metadata is malformed")
        files: list[dict[str, Any]] = []
        seen_paths: set[str] = set()
        for item in raw_files:
            if not isinstance(item, dict):
                raise ProposalError("Persisted ChangeSet file metadata is malformed")
            file_path = str(item.get("file_path") or "")
            if file_path:
                candidate = Path(file_path)
                if (
                    candidate.is_absolute()
                    or candidate.drive
                    or ".." in candidate.parts
                ):
                    raise ProposalError("Persisted ChangeSet contains an unsafe file path")
                key = candidate.as_posix().casefold()
                if key in seen_paths:
                    raise ProposalError("Persisted ChangeSet contains duplicate file paths")
                seen_paths.add(key)
            files.append(
                {
                    "proposal_id": str(item.get("proposal_id") or ""),
                    "file_path": file_path,
                    "original_hash": str(item.get("original_hash") or ""),
                    "proposed_hash": str(item.get("proposed_hash") or ""),
                    "operation": str(item.get("operation") or "modify"),
                    "included": bool(item.get("included", True)),
                    "review_status": str(item.get("review_status") or ""),
                    "application_status": str(item.get("application_status") or ""),
                    "verification_status": str(item.get("verification_status") or ""),
                    "plan_id": str(item.get("plan_id") or ""),
                    "plan_revision": int(item.get("plan_revision") or 0),
                    "step_ids": [str(v) for v in (item.get("step_ids") or []) if str(v)],
                    "evidence": [str(v) for v in (item.get("evidence") or []) if str(v)],
                }
            )
        return cls(
            change_set_id=change_set_id,
            task_id=str(raw.get("task_id") or ""),
            workspace_id=str(raw.get("workspace_id") or ""),
            workspace_root=workspace_root,
            plan_id=str(raw.get("plan_id") or ""),
            plan_revision=int(raw.get("plan_revision") or 0),
            step_ids=[str(v) for v in (raw.get("step_ids") or []) if str(v)][:128],
            evidence=[str(v) for v in (raw.get("evidence") or []) if str(v)][:128],
            state=state,
            historical_state=str(raw.get("historical_state") or ""),
            review_status=str(raw.get("review_status") or "pending"),
            approval_status=str(raw.get("approval_status") or "not_approved"),
            historical_approval_status=str(raw.get("historical_approval_status") or ""),
            rejection_reason=str(raw.get("rejection_reason") or "")[:500],
            transaction_id=str(raw.get("transaction_id") or ""),
            application_status=str(raw.get("application_status") or "not_applied"),
            verification_status=str(raw.get("verification_status") or "not_verified"),
            rollback_status=str(raw.get("rollback_status") or "not_rolled_back"),
            recovery_status=str(raw.get("recovery_status") or ""),
            recovery_classification=str(raw.get("recovery_classification") or ""),
            requires_reapproval=bool(raw.get("requires_reapproval")),
            created_at=float(raw.get("created_at") or 0.0),
            updated_at=float(raw.get("updated_at") or 0.0),
            last_error=str(raw.get("last_error") or "")[:500],
            user_action=str(raw.get("user_action") or "")[:200],
            files=files,
        )


class ChangeSetService:
    """Create and review multi-file change sets, then drive the transaction engine."""

    def __init__(
        self,
        proposal_service: ChangeProposalService | None = None,
        *,
        application_root: Path | str | None = None,
        coordinator: Any | None = None,
        permissions: AgentPermissionModel | None = None,
        storage: Any | None = None,
        clock: Callable[[], float] | None = None,
        default_ttl_seconds: float = 1800.0,
        max_files: int = 64,
        max_total_bytes: int = 2_000_000,
        progress_callback: Callable[[str, str, dict[str, Any]], Any] | None = None,
        plan_scope_validator: Callable[[ChangeSet], tuple[bool, str]] | None = None,
    ) -> None:
        self.proposal_service = proposal_service
        self.plan_scope_validator = plan_scope_validator
        if proposal_service is not None:
            coordinator = coordinator if coordinator is not None else proposal_service.coordinator
            permissions = permissions if permissions is not None else proposal_service.permissions
            storage = storage if storage is not None else proposal_service.storage
            clock = clock if clock is not None else proposal_service.clock
            store = proposal_service.application_boundary.store
        else:
            store = ApplicationStore(application_root)
        self.coordinator = coordinator
        self.permissions = permissions or AgentPermissionModel()
        self.storage = storage
        self.clock = clock or time.time
        self.default_ttl_seconds = max(0.0, float(default_ttl_seconds))
        self.max_files = max(1, int(max_files))
        self.max_total_bytes = max(1, int(max_total_bytes))
        self._change_sets: dict[str, ChangeSet] = {}
        self._recovered_records: dict[str, ChangeSetRecoveryRecord] = {}
        self.recovery_issues: list[str] = []
        self.persistence_error = ""
        self._lock = threading.RLock()
        self._closed = False
        self.audit_events: list[dict[str, Any]] = []
        self.transaction_engine = ChangeSetTransactionEngine(
            store=store,
            coordinator=self.coordinator,
            permissions=self.permissions,
            clock=self.clock,
            audit_callback=self._engine_audit,
            progress_callback=progress_callback,
        )
        self._load_persisted_metadata()

    def _load_persisted_metadata(self) -> None:
        load_error = str(getattr(self.store, "workflow_load_error", "") or "")
        if load_error:
            self.recovery_issues.append(
                f"ChangeSet metadata could not be loaded: {load_error}"
            )
            return
        try:
            section = self.store.get_workflow_section("coding_changesets")
        except Exception as exc:
            self.recovery_issues.append(f"ChangeSet metadata unavailable: {exc}")
            return
        if section is None:
            return
        if not isinstance(section, dict) or section.get("version") != 1:
            self.recovery_issues.append(
                "ChangeSet metadata version or shape is incompatible"
            )
            return
        raw_records = section.get("change_sets")
        if not isinstance(raw_records, list):
            self.recovery_issues.append("ChangeSet metadata section is malformed")
            return
        for index, raw in enumerate(raw_records[:200]):
            try:
                record = ChangeSetRecoveryRecord.from_persisted_dict(raw)
            except Exception as exc:
                self.recovery_issues.append(
                    f"Persisted ChangeSet record #{index + 1} rejected: {exc}"
                )
                continue
            if record.change_set_id in self._recovered_records:
                self.recovery_issues.append(
                    f"Duplicate persisted ChangeSet id rejected: {record.change_set_id}"
                )
                continue
            if len(record.files) > self.max_files:
                self.recovery_issues.append(
                    f"Persisted ChangeSet {record.change_set_id} exceeds the file limit"
                )
                continue
            self._recovered_records[record.change_set_id] = record

    def recovery_records(self) -> list[ChangeSetRecoveryRecord]:
        with self._lock:
            return list(self._recovered_records.values())

    def get_recovered(self, change_set_id: str) -> ChangeSetRecoveryRecord | None:
        with self._lock:
            return self._recovered_records.get(str(change_set_id or ""))

    @staticmethod
    def _file_metadata(item: ChangeSetFile) -> dict[str, Any]:
        return {
            "proposal_id": item.proposal_id,
            "file_path": item.file_path,
            "original_hash": item.original_hash,
            "proposed_hash": item.proposed_hash,
            "operation": item.operation or "modify",
            "included": item.included,
            "review_status": item.review_status,
            "application_status": item.application_status,
            "verification_status": item.verification_status,
            "plan_id": item.plan_id,
            "plan_revision": item.plan_revision,
            "step_ids": list(item.step_ids),
            "evidence": list(item.evidence),
        }

    def _metadata_for(self, change_set: ChangeSet) -> ChangeSetRecoveryRecord:
        first = change_set.files[0] if change_set.files else None
        return ChangeSetRecoveryRecord(
            change_set_id=change_set.change_set_id,
            task_id=change_set.task_id,
            workspace_id=change_set.workspace_id,
            workspace_root=change_set.workspace_root,
            plan_id=str(getattr(first, "plan_id", "") or "") if first else "",
            plan_revision=int(getattr(first, "plan_revision", 0) or 0) if first else 0,
            step_ids=sorted(
                {
                    str(step_id)
                    for item in change_set.files
                    for step_id in (getattr(item, "step_ids", []) or [])
                }
            ),
            evidence=sorted(
                {
                    str(ev)
                    for item in change_set.files
                    for ev in (getattr(item, "evidence", []) or [])
                }
            ),
            state=change_set.state.value,
            historical_state=change_set.state.value,
            review_status=change_set.review_status,
            approval_status=change_set.approval_status,
            historical_approval_status=(
                "approved" if change_set.approval_status == "approved" else ""
            ),
            rejection_reason=change_set.rejection_reason,
            transaction_id=change_set.transaction_id,
            application_status=change_set.application_status,
            verification_status=change_set.verification_status,
            rollback_status=change_set.rollback_status,
            recovery_status=change_set.recovery_status,
            recovery_classification=(
                ChangeSetRecoveryClassification.RECOVERED_COMPLETED.value
                if change_set.state is ChangeSetState.VERIFIED
                else (
                    ChangeSetRecoveryClassification.RECOVERED_APPLIED.value
                    if change_set.state is ChangeSetState.APPLIED
                    else ""
                )
            ),
            requires_reapproval=change_set.state is ChangeSetState.APPROVED,
            created_at=change_set.created_at,
            updated_at=self.clock(),
            last_error=change_set.last_error,
            files=[self._file_metadata(item) for item in change_set.files],
        )

    def _persist_metadata(self) -> None:
        try:
            combined: dict[str, ChangeSetRecoveryRecord] = {}
            for record in self._recovered_records.values():
                combined[record.change_set_id] = record
            for change_set in self._change_sets.values():
                combined[change_set.change_set_id] = self._metadata_for(change_set)
            bounded = sorted(combined.values(), key=lambda value: value.updated_at)[-200:]
            self.store.save_workflow_section(
                "coding_changesets",
                {
                    "version": 1,
                    "change_sets": [item.to_persisted_dict() for item in bounded],
                },
            )
            self.persistence_error = ""
        except Exception as exc:
            self.persistence_error = str(exc)

    def _persist_metadata_locked(self) -> None:
        self._persist_metadata()
        if self.persistence_error:
            raise ProposalError(
                "ChangeSet metadata could not be persisted: "
                + self.persistence_error[:200]
            )

    def _persist_or_restore_locked(
        self, change_set: ChangeSet, snapshot: ChangeSet
    ) -> None:
        try:
            self._persist_metadata_locked()
        except ProposalError:
            change_set.__dict__.update(snapshot.__dict__)
            raise

    def reconcile_recovered_metadata(
        self,
        task_service: Any,
        plan_service: Any,
        session_validator: Callable[[str], bool] | None = None,
        *,
        actor: str = "kali",
    ) -> list[ChangeSetRecoveryRecord]:
        """Classify durable ChangeSet metadata against tasks, plans and journals."""
        if actor == "model":
            raise ProposalPermissionDenied(
                "The model cannot alter ChangeSet recovery classifications"
            )
        if actor not in {"kali", USER_ACTOR}:
            raise ProposalPermissionDenied("Unsupported recovery actor")
        with self._lock:
            for record in self._recovered_records.values():
                self._classify_recovered_record_locked(
                    record, task_service, plan_service, session_validator
                )
            self._persist_metadata_locked()
            return list(self._recovered_records.values())

    def _classify_recovered_record_locked(
        self,
        record: ChangeSetRecoveryRecord,
        task_service: Any,
        plan_service: Any,
        session_validator: Callable[[str], bool] | None,
    ) -> None:
        if not record.historical_state:
            record.historical_state = record.state
        if (
            record.state not in {"applied", "verified", "rolled_back"}
            and (
                record.approval_status == "approved"
                or record.historical_state == ChangeSetState.APPROVED.value
                or record.historical_approval_status == "approved"
            )
        ):
            record.historical_approval_status = "approved"
            record.requires_reapproval = True
            record.approval_status = "requires_reapproval"
        previous = (
            record.state,
            record.approval_status,
            record.recovery_classification,
            record.requires_reapproval,
            record.user_action,
        )
        workspace = Path(record.workspace_root)
        if not workspace.is_dir():
            record.recovery_classification = (
                ChangeSetRecoveryClassification.STALE_WORKSPACE.value
            )
            record.user_action = "Re-select the original workspace; recovery cannot continue."
            self._touch_recovered_record(record, previous)
            return
        try:
            workspace_resolved = workspace.resolve()
        except OSError:
            record.recovery_classification = (
                ChangeSetRecoveryClassification.STALE_WORKSPACE.value
            )
            record.user_action = "Re-select a readable workspace."
            self._touch_recovered_record(record, previous)
            return
        if record.workspace_id and str(Path(record.workspace_id).resolve()) != str(
            workspace_resolved
        ):
            record.recovery_classification = (
                ChangeSetRecoveryClassification.STALE_WORKSPACE.value
            )
            record.user_action = "Inspect metadata; workspace identity does not match."
            self._touch_recovered_record(record, previous)
            return
        task = task_service.get(record.task_id) if record.task_id else None
        if task is None:
            record.recovery_classification = (
                ChangeSetRecoveryClassification.CORRUPT_RECORD.value
            )
            record.user_action = "Inspect metadata; the associated coding task is missing."
            self._touch_recovered_record(record, previous)
            return
        task_workspace = str(getattr(task, "workspace_root", "") or "")
        try:
            if Path(task_workspace).resolve() != workspace_resolved:
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.STALE_WORKSPACE.value
                )
                record.user_action = (
                    "Do not recover this ChangeSet in a different workspace."
                )
                self._touch_recovered_record(record, previous)
                return
        except OSError:
            record.recovery_classification = (
                ChangeSetRecoveryClassification.STALE_WORKSPACE.value
            )
            record.user_action = "Task workspace is unavailable."
            self._touch_recovered_record(record, previous)
            return
        plan = None
        plan_id = record.plan_id or str(getattr(task, "plan_id", "") or "")
        if plan_id:
            plan = plan_service.get(plan_id)
            if plan is None:
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.STALE_PLAN.value
                )
                record.user_action = (
                    "Request proposal regeneration; the implementation plan is unavailable."
                )
                self._touch_recovered_record(record, previous)
                return
            plan_workspace = str(getattr(plan, "workspace_root", "") or "")
            try:
                if plan_workspace and Path(plan_workspace).resolve() != workspace_resolved:
                    record.recovery_classification = (
                        ChangeSetRecoveryClassification.STALE_WORKSPACE.value
                    )
                    record.user_action = "Plan belongs to another workspace."
                    self._touch_recovered_record(record, previous)
                    return
            except OSError:
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.STALE_WORKSPACE.value
                )
                record.user_action = "Plan workspace is unavailable."
                self._touch_recovered_record(record, previous)
                return
            if (
                record.plan_revision
                and int(getattr(plan, "revision", 0) or 0) != record.plan_revision
            ):
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.STALE_PLAN.value
                )
                record.user_action = (
                    "Request proposal regeneration under the current plan revision."
                )
                self._touch_recovered_record(record, previous)
                return
            validation = getattr(
                getattr(plan, "validation_status", ""), "value", getattr(plan, "validation_status", "")
            )
            decision = getattr(
                getattr(plan, "user_decision", ""), "value", getattr(plan, "user_decision", "")
            )
            if (
                validation != "valid"
                or decision != "accepted"
                or str(getattr(plan, "decision_actor", "") or "") != USER_ACTOR
            ):
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.STALE_PLAN.value
                )
                record.user_action = (
                    "Review and explicitly accept the current implementation plan before new work."
                )
                self._touch_recovered_record(record, previous)
                return
            valid_steps = {
                str(getattr(step, "step_id", "") or "")
                for step in list(getattr(plan, "steps", []) or [])[:512]
            }
            if record.step_ids and any(step not in valid_steps for step in record.step_ids):
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.STALE_PLAN.value
                )
                record.user_action = (
                    "Step scope no longer matches the accepted plan; request fresh planning."
                )
                self._touch_recovered_record(record, previous)
                return
        tx = None
        store = self.store
        if record.transaction_id:
            candidate = store.get_transaction(record.transaction_id)
            if candidate is not None:
                if candidate.change_set_id != record.change_set_id:
                    record.recovery_classification = (
                        ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
                    )
                    record.user_action = "Inspect transaction recovery details; identity mismatch."
                    self._touch_recovered_record(record, previous)
                    return
                tx = candidate
        if tx is None:
            tx = store.find_transaction_for_change_set(record.change_set_id)
        if record.transaction_id and tx is not None and tx.transaction_id != record.transaction_id:
            record.recovery_classification = (
                ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
            )
            record.user_action = "Inspect transaction recovery; transaction reference changed."
            self._touch_recovered_record(record, previous)
            return
        if record.transaction_id and tx is None:
            record.recovery_classification = (
                ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
            )
            record.user_action = (
                "Transaction evidence referenced by this ChangeSet is missing; inspect recovery."
            )
            self._touch_recovered_record(record, previous)
            return
        tx_state = str(getattr(tx, "state", "") or "") if tx is not None else ""
        if tx is not None:
            tx_workspace = str(getattr(tx, "workspace_root", "") or "")
            try:
                if tx_workspace and Path(tx_workspace).resolve() != workspace_resolved:
                    record.recovery_classification = (
                        ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
                    )
                    record.user_action = "Transaction belongs to another workspace."
                    self._touch_recovered_record(record, previous)
                    return
            except OSError:
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
                )
                record.user_action = "Transaction workspace is unavailable."
                self._touch_recovered_record(record, previous)
                return
        if tx_state in {"preparing", "prepared", "applying", "rolling_back"}:
            record.recovery_classification = (
                ChangeSetRecoveryClassification.TRANSACTION_INCOMPLETE.value
            )
            record.user_action = "Open transaction recovery before any further work."
            self._touch_recovered_record(record, previous)
            return
        if tx_state == "partial_failure":
            record.state = ChangeSetState.PARTIAL_FAILURE.value
            record.rollback_status = "partial"
            record.recovery_classification = (
                ChangeSetRecoveryClassification.ROLLBACK_REQUIRED.value
            )
            record.user_action = "Inspect transaction recovery and rollback evidence."
            self._touch_recovered_record(record, previous)
            return
        if tx_state == "manual_recovery_required":
            record.state = ChangeSetState.MANUAL_RECOVERY_REQUIRED.value
            record.recovery_classification = (
                ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
            )
            record.user_action = "Inspect transaction recovery details."
            self._touch_recovered_record(record, previous)
            return
        if tx_state == "committed":
            if not self._committed_evidence_matches(workspace_resolved, tx):
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
                )
                record.user_action = (
                    "Transaction reports committed but current file evidence differs."
                )
                self._touch_recovered_record(record, previous)
                return
            verified = str(getattr(tx, "verification_status", "")) == "verified" or (
                record.state == ChangeSetState.VERIFIED.value
            )
            record.state = (
                ChangeSetState.VERIFIED.value if verified else ChangeSetState.APPLIED.value
            )
            record.application_status = "applied"
            record.verification_status = "verified" if verified else "not_verified"
            record.transaction_id = tx.transaction_id
            record.recovery_classification = (
                ChangeSetRecoveryClassification.RECOVERED_COMPLETED.value
                if verified
                else ChangeSetRecoveryClassification.RECOVERED_APPLIED.value
            )
            record.user_action = (
                "No action required; inspect transaction metadata if needed."
            )
            self._touch_recovered_record(record, previous)
            return
        if tx_state == "rolled_back":
            record.state = ChangeSetState.ROLLED_BACK.value
            record.rollback_status = "rolled_back"
            record.recovery_classification = (
                ChangeSetRecoveryClassification.NEEDS_REGENERATION.value
            )
            record.user_action = "The previous transaction was rolled back; request a fresh proposal."
            self._touch_recovered_record(record, previous)
            return
        if tx_state == "failed" and record.state not in {
            ChangeSetState.APPLIED.value,
            ChangeSetState.VERIFIED.value,
        }:
            record.state = ChangeSetState.FAILED.value
            record.recovery_classification = (
                ChangeSetRecoveryClassification.NEEDS_REGENERATION.value
            )
            record.user_action = "The previous transaction failed; request a fresh proposal."
            self._touch_recovered_record(record, previous)
            return
        if tx_state and tx_state not in {"failed"}:
            record.recovery_classification = (
                ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
            )
            record.user_action = "Transaction state is not safely reconcilable."
            self._touch_recovered_record(record, previous)
            return
        if record.state in {ChangeSetState.APPLIED.value, ChangeSetState.VERIFIED.value}:
            record.recovery_classification = (
                ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
            )
            record.user_action = (
                "ChangeSet claims application without matching committed transaction evidence."
            )
            self._touch_recovered_record(record, previous)
            return
        if record.state in {
            ChangeSetState.REJECTED.value,
            ChangeSetState.EXPIRED.value,
            ChangeSetState.INVALIDATED.value,
            ChangeSetState.FAILED.value,
            ChangeSetState.PARTIAL_FAILURE.value,
            ChangeSetState.MANUAL_RECOVERY_REQUIRED.value,
            ChangeSetState.ROLLED_BACK.value,
        }:
            record.recovery_classification = (
                ChangeSetRecoveryClassification.NEEDS_REGENERATION.value
            )
            record.user_action = "Request a fresh proposal through the normal workflow."
            self._touch_recovered_record(record, previous)
            return
        for item in record.files:
            if not item.get("included", True):
                continue
            relative = str(item.get("file_path") or "")
            try:
                target = (workspace_resolved / relative).resolve()
                target.relative_to(workspace_resolved)
            except (OSError, ValueError):
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.STALE_SOURCE.value
                )
                record.user_action = "Request proposal regeneration; path is unsafe."
                self._touch_recovered_record(record, previous)
                return
            if not target.is_file():
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.STALE_SOURCE.value
                )
                record.user_action = "Request proposal regeneration; source file is missing."
                self._touch_recovered_record(record, previous)
                return
            original_hash = str(item.get("original_hash") or "")
            if original_hash and _sha256_path(target) != original_hash:
                record.recovery_classification = (
                    ChangeSetRecoveryClassification.STALE_SOURCE.value
                )
                record.user_action = "Request proposal regeneration; source file changed."
                self._touch_recovered_record(record, previous)
                return
        if self.coordinator is not None:
            lock_owner = getattr(self.coordinator, "lock_owner", None)
            if callable(lock_owner):
                for item in record.files:
                    if not item.get("included", True):
                        continue
                    relative = str(item.get("file_path") or "")
                    try:
                        target = (workspace_resolved / relative).resolve()
                        target.relative_to(workspace_resolved)
                        owner = lock_owner(str(target), cwd=str(workspace_resolved))
                    except Exception:
                        owner = None
                    if owner and owner not in {
                        record.change_set_id,
                        record.task_id,
                    }:
                        record.recovery_classification = (
                            ChangeSetRecoveryClassification.MANUAL_RECOVERY_REQUIRED.value
                        )
                        record.user_action = (
                            "A target file is owned by another active operation; "
                            "do not force-unlock or recover over it."
                        )
                        self._touch_recovered_record(record, previous)
                        return
        if session_validator is not None:
            session_id = str(getattr(task, "session_id", "") or "")
            if session_id:
                try:
                    live = bool(session_validator(session_id))
                except Exception:
                    live = False
                if not live:
                    record.recovery_classification = (
                        ChangeSetRecoveryClassification.SESSION_INVALIDATED.value
                    )
                    record.user_action = (
                        "Start a fresh session and request proposal regeneration."
                    )
                    self._touch_recovered_record(record, previous)
                    return
        if (
            record.historical_approval_status == "approved"
            or record.historical_state == ChangeSetState.APPROVED.value
        ):
            record.historical_state = ChangeSetState.APPROVED.value
            record.approval_status = "requires_reapproval"
            record.requires_reapproval = True
        record.state = (
            ChangeSetState.REVIEWED.value
            if record.state == ChangeSetState.REVIEWED.value
            else ChangeSetState.READY_FOR_REVIEW.value
        )
        record.review_status = "pending"
        record.recovery_classification = (
            ChangeSetRecoveryClassification.NEEDS_USER_REVIEW.value
        )
        record.user_action = (
            "Review recovered metadata; proposal content must be regenerated before any application."
        )
        self._touch_recovered_record(record, previous)

    def _touch_recovered_record(
        self,
        record: ChangeSetRecoveryRecord,
        previous: tuple[Any, ...],
    ) -> None:
        current = (
            record.state,
            record.approval_status,
            record.recovery_classification,
            record.requires_reapproval,
            record.user_action,
        )
        if current != previous:
            record.updated_at = self.clock()

    @staticmethod
    def _committed_evidence_matches(workspace_root: Path, tx: Any) -> bool:
        files = list(getattr(tx, "files", []) or [])
        if not files:
            return False
        for item in files:
            status = str(getattr(item, "status", "") or "")
            if status not in {"applied", "verified"}:
                return False
            relative = str(getattr(item, "file_path", "") or "")
            try:
                target = (workspace_root / relative).resolve()
                target.relative_to(workspace_root)
            except (OSError, ValueError):
                return False
            if not target.is_file():
                return False
            expected = str(
                getattr(item, "applied_hash", "")
                or getattr(item, "proposed_hash", "")
                or ""
            )
            if not expected or _sha256_path(target) != expected:
                return False
        return True

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def store(self) -> ApplicationStore:
        return self.transaction_engine.store

    def _require_open(self) -> None:
        if self._closed:
            raise ProposalError("Change set service is closed")

    def get(self, change_set_id: str) -> ChangeSet | None:
        with self._lock:
            return self._change_sets.get(str(change_set_id))

    def list_all(self) -> list[ChangeSet]:
        with self._lock:
            return list(self._change_sets.values())

    def _require(self, change_set_id: str) -> ChangeSet:
        change_set = self._change_sets.get(str(change_set_id))
        if change_set is None:
            raise ProposalNotFound(f"Unknown change set: {change_set_id}")
        return change_set

    def _audit(
        self,
        event: str,
        change_set: ChangeSet | None = None,
        *,
        reason: str = "",
        allowed: bool | None = None,
        metadata: dict[str, Any] | None = None,
        change_set_id: str | None = None,
    ) -> dict[str, Any]:
        row = {
            "event": event,
            "time": self.clock(),
            "change_set_id": change_set.change_set_id if change_set else (change_set_id or ""),
            "workspace_id": change_set.workspace_id if change_set else "",
            "state": change_set.state.value if change_set else "",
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
                    "change_set_id": row["change_set_id"],
                    "workspace_id": row["workspace_id"],
                    "state": row["state"],
                    "reason": row["reason"],
                }
                for key in (
                    "transaction_id",
                    "file_path",
                    "status",
                    "classification",
                    "restored_files",
                    "conflicting_files",
                    "failed_files",
                    "file_count",
                    "backups",
                    "operation",
                ):
                    if key in row:
                        args[key] = row[key]
                self.storage.log_audit(
                    "change-sets",
                    event,
                    args,
                    {"allowed": row.get("allowed")},
                    approved=bool(allowed),
                )
            except Exception:
                pass
        return row

    def _engine_audit(self, event: str, payload: dict[str, Any]) -> None:
        change_set_id = str(payload.get("change_set_id") or "")
        change_set = self._change_sets.get(change_set_id)
        metadata = {
            key: value
            for key, value in payload.items()
            if key
            in {
                "transaction_id",
                "file_path",
                "status",
                "metadata",
                "applied_files",
                "failed_files",
                "conflicting_files",
                "restored_files",
                "classification",
            }
            and value not in (None, "", [], {})
        }
        if isinstance(payload.get("metadata"), dict):
            metadata.pop("metadata", None)
            metadata.update(payload["metadata"])
        self._audit(
            event,
            change_set,
            reason=str(payload.get("reason") or ""),
            allowed=payload.get("allowed"),
            metadata=metadata,
            change_set_id=change_set_id,
        )

    def _release_locks(self, change_set: ChangeSet, paths: list[str] | None = None) -> None:
        if self.coordinator is None:
            return
        if paths is None:
            paths = [item.file_path for item in change_set.files]
        actual = [str(Path(change_set.workspace_root) / path) for path in paths]
        try:
            self.coordinator.unlock_files(change_set.change_set_id, actual)
        except Exception:
            pass

    def _lock_files(
        self, change_set_id: str, root: Path, paths: list[str], *, task_id: str = ""
    ) -> None:
        if self.coordinator is None:
            return
        actual = [str(root / path) for path in paths]
        if task_id and task_id != change_set_id:
            for path in actual:
                try:
                    owner = self.coordinator.lock_owner(path, cwd=str(root))
                    if owner == task_id:
                        self.coordinator.unlock_files(task_id, [path], cwd=str(root))
                except Exception:
                    pass
        try:
            self.coordinator.lock_files(change_set_id, actual, cwd=str(root))
        except FileLockConflict as exc:
            self._release_locks_paths(change_set_id, root, paths)
            raise ProposalError(
                f"Another operation already owns a target file: {exc}"
            ) from exc

    def _release_locks_paths(self, owner: str, root: Path, paths: list[str]) -> None:
        if self.coordinator is None:
            return
        try:
            self.coordinator.unlock_files(
                owner, [str(root / path) for path in paths], cwd=str(root)
            )
        except Exception:
            pass

    def _workspace_ok(
        self, change_set: ChangeSet, workspace_root: Path | str | None
    ) -> bool:
        if workspace_root is None:
            return True
        return str(Path(workspace_root).resolve()) == change_set.workspace_id

    def _ensure_workspace(
        self, change_set: ChangeSet, workspace_root: Path | str | None
    ) -> None:
        if not self._workspace_ok(change_set, workspace_root):
            if change_set.state in {
                ChangeSetState.DRAFT,
                ChangeSetState.READY_FOR_REVIEW,
                ChangeSetState.REVIEWED,
                ChangeSetState.APPROVED,
            }:
                self._invalidate_locked(change_set, "workspace changed while change set was pending")
            raise WorkspaceMismatchError("Change set belongs to a different workspace")

    def _ensure_open(self) -> None:
        if self._closed:
            raise ProposalError("Change set service is closed")

    def _ensure_user(self, actor: str, action: str) -> None:
        if actor != USER_ACTOR:
            raise ProposalPermissionDenied(
                f"Only an explicit user action may {action} a change set"
            )

    def _ensure_fresh(self, change_set: ChangeSet) -> None:
        if change_set.is_expired(self.clock()):
            if change_set.state not in {
                ChangeSetState.VERIFIED,
                ChangeSetState.ROLLED_BACK,
                ChangeSetState.REJECTED,
                ChangeSetState.EXPIRED,
                ChangeSetState.INVALIDATED,
                ChangeSetState.MANUAL_RECOVERY_REQUIRED,
            }:
                snapshot = copy.deepcopy(change_set)
                change_set.state = ChangeSetState.EXPIRED
                self._release_locks(change_set)
                self._audit(
                    "change_set_modified",
                    change_set,
                    reason="change set expired",
                    allowed=False,
                )
                self._persist_or_restore_locked(change_set, snapshot)
            raise ProposalExpiredError("Change set has expired")

    def _invalidate_locked(self, change_set: ChangeSet, reason: str) -> None:
        if change_set.state in {
            ChangeSetState.VERIFIED,
            ChangeSetState.ROLLED_BACK,
            ChangeSetState.REJECTED,
            ChangeSetState.EXPIRED,
            ChangeSetState.INVALIDATED,
            ChangeSetState.MANUAL_RECOVERY_REQUIRED,
        }:
            return
        snapshot = copy.deepcopy(change_set)
        change_set.state = ChangeSetState.INVALIDATED
        change_set.last_error = reason
        self._release_locks(change_set)
        self._audit(
            "change_set_modified",
            change_set,
            reason=reason,
            allowed=False,
            metadata={"status": "invalidated"},
        )
        self._persist_or_restore_locked(change_set, snapshot)

    def _validate_included_targets(
        self, change_set: ChangeSet, *, invalidate: bool
    ) -> list[str]:
        stale: list[str] = []
        for item in change_set.included_files:
            try:
                if item.operation == "create":
                    validate_workspace_destination(change_set.workspace_root, item.file_path)
                    item.validation_status = "valid"
                    continue
                target = validate_workspace_target(change_set.workspace_root, item.file_path)
                if _sha256_path(target) != item.original_hash:
                    item.validation_status = "stale"
                    stale.append(item.file_path)
                else:
                    item.validation_status = "valid"
            except (ProposalError, OSError):
                item.validation_status = "stale"
                stale.append(item.file_path)
        if stale and invalidate:
            reason = "target files changed after change set creation: " + ", ".join(stale)
            self._invalidate_locked(change_set, reason)
            self._audit(
                "stale_proposal_rejected",
                change_set,
                reason=reason,
                allowed=False,
                metadata={"stale_files": stale},
            )
            raise StaleProposalError(reason)
        return stale

    def create_change_set(
        self,
        workspace_root: Path | str,
        files: list[dict[str, Any]],
        *,
        task_id: str = "",
        summary: str = "",
        instruction: str = "",
        ttl_seconds: float | None = None,
        verification_suggestions: list[str] | None = None,
    ) -> ChangeSet:
        self._ensure_open()
        root = Path(workspace_root).resolve()
        if not files:
            raise ProposalError("A change set requires at least one file proposal")
        if len(files) > self.max_files:
            raise ProposalError(
                f"Change set exceeds the maximum file count ({self.max_files})"
            )
        now = self.clock()
        ttl = (
            self.default_ttl_seconds
            if ttl_seconds is None
            else max(0.0, float(ttl_seconds))
        )
        change_set_id = f"cs_{uuid.uuid4().hex[:12]}"
        seen_paths: set[str] = set()
        total_bytes = 0
        file_models: list[ChangeSetFile] = []
        for raw in files:
            if not isinstance(raw, dict):
                raise ProposalError("Each change set file entry must be a mapping")
            raw_path = str(
                raw.get("file_path")
                or raw.get("path")
                or raw.get("relative_path")
                or ""
            ).strip()
            if not raw_path:
                raise ProposalError("Change set file path is required")
            operation = str(raw.get("operation") or "modify").strip().lower()
            if operation not in {"modify", "replace", "create", "delete"}:
                raise ProposalError(f"Unsupported file operation: {operation!r}")
            try:
                if operation == "create":
                    target = validate_workspace_destination(root, raw_path)
                else:
                    target = validate_workspace_target(root, raw_path)
                relative = target.relative_to(root).as_posix()
            except (ProposalError, ValueError) as exc:
                raise ProposalError(str(exc)) from exc
            key = relative.casefold()
            if key in seen_paths:
                raise ProposalError(f"Duplicate target path in change set: {relative}")
            seen_paths.add(key)
            if operation == "create":
                original_content = ""
            else:
                original_content = str(raw.get("original_content", ""))
            proposed_content = str(raw.get("proposed_content", ""))
            total_bytes += len(proposed_content.encode("utf-8"))
            if total_bytes > self.max_total_bytes:
                raise ProposalError(
                    f"Change set exceeds the maximum proposed content size ({self.max_total_bytes} bytes)"
                )
            original_hash = _sha256_text(original_content)
            if operation != "create" and _sha256_path(target) != original_hash:
                raise StaleProposalError(
                    f"Target file changed before change set was created: {relative}"
                )
            proposed_hash = _sha256_text(proposed_content)
            additions, deletions = _line_counts(original_content, proposed_content)
            file_models.append(
                ChangeSetFile(
                    proposal_id=f"csf_{uuid.uuid4().hex[:12]}",
                    workspace_id=str(root),
                    workspace_root=str(root),
                    file_path=relative,
                    original_hash=original_hash,
                    original_content=original_content,
                    proposed_content=proposed_content,
                    proposed_hash=proposed_hash,
                    patch=_unified_diff(original_content, proposed_content, relative),
                    changed_ranges=changed_line_ranges(original_content, proposed_content),
                    additions=additions,
                    deletions=deletions,
                    summary=str(raw.get("summary") or f"Proposed change to {relative}"),
                    instruction=str(raw.get("instruction") or instruction or ""),
                    plan_id=str(raw.get("plan_id") or ""),
                    plan_revision=int(raw.get("plan_revision") or 0),
                    step_ids=[str(v) for v in (raw.get("step_ids") or [])],
                    evidence=[str(v) for v in (raw.get("evidence") or [])],
                    operation=operation,
                )
            )
        change_set = ChangeSet(
            change_set_id=change_set_id,
            task_id=str(task_id or ""),
            workspace_id=str(root),
            workspace_root=str(root),
            summary=str(
                summary
                or f"Change set with {len(file_models)} file proposal(s)"
            ),
            instruction=str(instruction or ""),
            created_at=now,
            expires_at=now + ttl,
            verification_suggestions=list(verification_suggestions or []),
            files=file_models,
        )
        paths = [item.file_path for item in file_models]
        try:
            self._lock_files(change_set_id, root, paths, task_id=change_set.task_id)
        except ProposalError:
            raise
        with self._lock:
            self._change_sets[change_set_id] = change_set
        self._audit(
            "change_set_created",
            change_set,
            reason="change set created for review",
            allowed=True,
            metadata={"file_count": len(file_models)},
        )
        try:
            self._persist_metadata_locked()
        except ProposalError:
            with self._lock:
                self._change_sets.pop(change_set_id, None)
            self._release_locks(change_set)
            raise
        return change_set

    def review_file(
        self,
        change_set_id: str,
        proposal_id: str,
        *,
        actor: str = USER_ACTOR,
        workspace_root: Path | str | None = None,
    ) -> ChangeSet:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            snapshot = copy.deepcopy(change_set)
            self._ensure_user(actor, "review")
            if change_set.state not in {
                ChangeSetState.READY_FOR_REVIEW,
                ChangeSetState.REVIEWED,
            }:
                raise InvalidProposalTransition(
                    f"Change set cannot be reviewed in state={change_set.state.value}"
                )
            self._ensure_workspace(change_set, workspace_root)
            self._ensure_fresh(change_set)
            item = change_set.get_file(proposal_id)
            if item is None or not item.included:
                raise ProposalError("File proposal is not included in this change set")
            try:
                self._validate_included_targets(change_set, invalidate=True)
            except StaleProposalError:
                raise
            item.review_status = "reviewed"
            if all(
                file.review_status == "reviewed"
                for file in change_set.included_files
            ):
                change_set.review_status = "reviewed"
                change_set.state = ChangeSetState.REVIEWED
            self._audit(
                "change_set_reviewed",
                change_set,
                reason=f"reviewed file {item.file_path}",
                allowed=True,
                metadata={"file_path": item.file_path},
            )
            self._persist_or_restore_locked(change_set, snapshot)
            return change_set

    def review_all(
        self,
        change_set_id: str,
        *,
        actor: str = USER_ACTOR,
        workspace_root: Path | str | None = None,
    ) -> ChangeSet:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            snapshot = copy.deepcopy(change_set)
            self._ensure_user(actor, "review")
            if change_set.state not in {
                ChangeSetState.READY_FOR_REVIEW,
                ChangeSetState.REVIEWED,
            }:
                raise InvalidProposalTransition(
                    f"Change set cannot be reviewed in state={change_set.state.value}"
                )
            self._ensure_workspace(change_set, workspace_root)
            self._ensure_fresh(change_set)
            self._validate_included_targets(change_set, invalidate=True)
            for item in change_set.included_files:
                item.review_status = "reviewed"
            change_set.review_status = "reviewed"
            change_set.state = ChangeSetState.REVIEWED
            self._audit(
                "change_set_reviewed",
                change_set,
                reason="all included files reviewed",
                allowed=True,
                metadata={"file_count": len(change_set.included_files)},
            )
            self._persist_or_restore_locked(change_set, snapshot)
            return change_set

    def exclude_file(
        self,
        change_set_id: str,
        proposal_id: str,
        *,
        actor: str = USER_ACTOR,
        workspace_root: Path | str | None = None,
    ) -> ChangeSet:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            snapshot = copy.deepcopy(change_set)
            self._ensure_user(actor, "modify")
            if change_set.state in {
                ChangeSetState.APPLIED,
                ChangeSetState.VERIFIED,
                ChangeSetState.ROLLED_BACK,
                ChangeSetState.REJECTED,
                ChangeSetState.EXPIRED,
                ChangeSetState.INVALIDATED,
                ChangeSetState.FAILED,
                ChangeSetState.PARTIAL_FAILURE,
                ChangeSetState.MANUAL_RECOVERY_REQUIRED,
            }:
                raise InvalidProposalTransition(
                    f"Change set cannot be modified in state={change_set.state.value}"
                )
            self._ensure_workspace(change_set, workspace_root)
            self._ensure_fresh(change_set)
            item = change_set.get_file(proposal_id)
            if item is None:
                raise ProposalError("File proposal is not part of this change set")
            if not item.included:
                return change_set
            item.included = False
            item.review_status = "excluded"
            item.application_status = "not_applied"
            self._release_locks(change_set, [item.file_path])
            if change_set.approval_status == "approved":
                change_set.approval_status = "not_approved"
            change_set.state = ChangeSetState.READY_FOR_REVIEW
            change_set.review_status = "pending"
            for other in change_set.included_files:
                other.review_status = "pending"
            self._audit(
                "change_set_modified",
                change_set,
                reason=f"excluded file {item.file_path}",
                allowed=True,
                metadata={
                    "file_path": item.file_path,
                    "included_file_count": len(change_set.included_files),
                },
            )
            self._persist_or_restore_locked(change_set, snapshot)
            return change_set

    def include_file(
        self,
        change_set_id: str,
        proposal_id: str,
        *,
        actor: str = USER_ACTOR,
        workspace_root: Path | str | None = None,
    ) -> ChangeSet:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            snapshot = copy.deepcopy(change_set)
            self._ensure_user(actor, "modify")
            if change_set.state in {
                ChangeSetState.APPLIED,
                ChangeSetState.VERIFIED,
                ChangeSetState.ROLLED_BACK,
                ChangeSetState.REJECTED,
                ChangeSetState.EXPIRED,
                ChangeSetState.INVALIDATED,
                ChangeSetState.FAILED,
                ChangeSetState.PARTIAL_FAILURE,
                ChangeSetState.MANUAL_RECOVERY_REQUIRED,
            }:
                raise InvalidProposalTransition(
                    f"Change set cannot be modified in state={change_set.state.value}"
                )
            self._ensure_workspace(change_set, workspace_root)
            self._ensure_fresh(change_set)
            item = change_set.get_file(proposal_id)
            if item is None:
                raise ProposalError("File proposal is not part of this change set")
            if item.included:
                return change_set
            if item.operation == "create":
                validate_workspace_destination(change_set.workspace_root, item.file_path)
            else:
                target = validate_workspace_target(change_set.workspace_root, item.file_path)
                if _sha256_path(target) != item.original_hash:
                    item.validation_status = "stale"
                    raise StaleProposalError(
                        f"Target file changed before inclusion: {item.file_path}"
                    )
            self._lock_files(
                change_set.change_set_id,
                Path(change_set.workspace_root),
                [item.file_path],
            )
            item.included = True
            item.review_status = "pending"
            item.validation_status = "valid"
            change_set.approval_status = "not_approved"
            change_set.state = ChangeSetState.READY_FOR_REVIEW
            change_set.review_status = "pending"
            for other in change_set.included_files:
                other.review_status = "pending"
            self._audit(
                "change_set_modified",
                change_set,
                reason=f"included file {item.file_path}",
                allowed=True,
                metadata={
                    "file_path": item.file_path,
                    "included_file_count": len(change_set.included_files),
                },
            )
            self._persist_or_restore_locked(change_set, snapshot)
            return change_set

    def approve(
        self,
        change_set_id: str,
        *,
        actor: str = USER_ACTOR,
        workspace_root: Path | str | None = None,
    ) -> ChangeSet:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            snapshot = copy.deepcopy(change_set)
            if actor != USER_ACTOR:
                self._audit(
                    "change_set_approved",
                    change_set,
                    reason="approval requires an explicit user action",
                    allowed=False,
                )
                raise ProposalPermissionDenied(
                    "Only an explicit user action may approve a change set"
                )
            if change_set.state is not ChangeSetState.REVIEWED:
                raise InvalidProposalTransition(
                    f"Change set must be reviewed before approval (state={change_set.state.value})"
                )
            included = change_set.included_files
            if not included:
                raise InvalidProposalTransition(
                    "Change set has no included file proposals to approve"
                )
            if any(item.review_status != "reviewed" for item in included):
                raise InvalidProposalTransition(
                    "Every included file must be reviewed before approving the change set"
                )
            if not self.permissions.can_execute(
                AgentCapability.APPROVE_CHANGE,
                actor=actor,
                proposal_state=change_set.state.value,
            ):
                raise ProposalPermissionDenied("Approval is not permitted")
            self._ensure_workspace(change_set, workspace_root)
            self._ensure_fresh(change_set)
            self._validate_included_targets(change_set, invalidate=True)
            change_set.state = ChangeSetState.APPROVED
            change_set.approval_status = "approved"
            change_set.review_status = "reviewed"
            self._audit(
                "change_set_approved",
                change_set,
                reason="explicit user approval of the reviewed change set",
                allowed=True,
                metadata={
                    "file_count": len(included),
                    "total_additions": change_set.total_additions,
                    "total_deletions": change_set.total_deletions,
                },
            )
            self._persist_or_restore_locked(change_set, snapshot)
            return change_set

    def reject(
        self,
        change_set_id: str,
        *,
        actor: str = USER_ACTOR,
        reason: str = "",
    ) -> ChangeSet:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            snapshot = copy.deepcopy(change_set)
            self._ensure_user(actor, "reject")
            if change_set.state in {
                ChangeSetState.APPLIED,
                ChangeSetState.VERIFIED,
                ChangeSetState.ROLLED_BACK,
            }:
                raise InvalidProposalTransition(
                    f"Applied change sets cannot be rejected (state={change_set.state.value})"
                )
            change_set.state = ChangeSetState.REJECTED
            change_set.rejection_reason = reason or "rejected"
            change_set.approval_status = "not_approved"
            for item in change_set.files:
                if item.included:
                    item.review_status = "rejected"
            self._release_locks(change_set)
            self._audit(
                "change_set_rejected",
                change_set,
                reason=reason or "rejected by user",
                allowed=False,
            )
            self._persist_or_restore_locked(change_set, snapshot)
            return change_set

    def invalidate(self, change_set_id: str, reason: str) -> ChangeSet:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            self._invalidate_locked(change_set, reason)
            return change_set

    def invalidate_workspace_change(
        self, new_workspace_root: str | Path
    ) -> int:
        """Invalidate pending ChangeSets belonging to a workspace no longer active."""
        try:
            new_root = str(Path(new_workspace_root).resolve())
        except OSError:
            new_root = str(new_workspace_root)
        changed = 0
        with self._lock:
            for change_set in list(self._change_sets.values()):
                if change_set.state in {
                    ChangeSetState.VERIFIED,
                    ChangeSetState.ROLLED_BACK,
                    ChangeSetState.REJECTED,
                    ChangeSetState.EXPIRED,
                    ChangeSetState.INVALIDATED,
                    ChangeSetState.MANUAL_RECOVERY_REQUIRED,
                }:
                    continue
                try:
                    current = str(Path(change_set.workspace_root).resolve())
                except OSError:
                    current = change_set.workspace_root
                if current != new_root:
                    self._invalidate_locked(
                        change_set,
                        "workspace changed while ChangeSet was pending",
                    )
                    changed += 1
        return changed

    def validate_current(self, change_set_id: str) -> tuple[bool, str]:
        with self._lock:
            change_set = self._require(change_set_id)
            if change_set.state in {
                ChangeSetState.APPLIED,
                ChangeSetState.VERIFIED,
                ChangeSetState.ROLLED_BACK,
                ChangeSetState.FAILED,
                ChangeSetState.PARTIAL_FAILURE,
                ChangeSetState.MANUAL_RECOVERY_REQUIRED,
            }:
                return False, f"state={change_set.state.value}"
            if change_set.state in {
                ChangeSetState.REJECTED,
                ChangeSetState.EXPIRED,
                ChangeSetState.INVALIDATED,
            }:
                return False, change_set.last_error or f"state={change_set.state.value}"
            if change_set.is_expired(self.clock()):
                try:
                    self._ensure_fresh(change_set)
                except ProposalExpiredError:
                    pass
                return False, "change set expired"
            if self.plan_scope_validator is not None:
                ok, reason = self.plan_scope_validator(change_set)
                if not ok:
                    self._invalidate_locked(change_set, reason or "plan scope is stale")
                    return False, reason or "plan scope is stale"
            try:
                self._validate_included_targets(change_set, invalidate=True)
            except StaleProposalError as exc:
                return False, str(exc)
            return True, ""

    def apply_change_set(
        self,
        change_set_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
        dirty_buffer_checker: Callable[[str], bool] | None = None,
    ) -> TransactionDecision:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            snapshot = copy.deepcopy(change_set)
            if change_set.state in {
                ChangeSetState.APPLIED,
                ChangeSetState.VERIFIED,
                ChangeSetState.ROLLED_BACK,
            } or change_set.transaction_id:
                decision = self.transaction_engine._deny(
                    change_set,
                    reason="duplicate transaction request for this change set",
                    status="duplicate",
                    transaction_id=change_set.transaction_id,
                )
                self._audit(
                    "change_set_modified",
                    change_set,
                    reason=decision.reason,
                    allowed=False,
                    metadata={"status": decision.status},
                )
                return decision
            if (
                change_set.state is not ChangeSetState.APPROVED
                or change_set.approval_status != "approved"
            ):
                decision = self.transaction_engine._deny(
                    change_set,
                    reason=f"change set is not approved (state={change_set.state.value})",
                    status="invalid_state",
                )
                self._audit(
                    "change_set_modified",
                    change_set,
                    reason=decision.reason,
                    allowed=False,
                    metadata={"status": decision.status},
                )
                return decision
            if self.plan_scope_validator is not None:
                ok, reason = self.plan_scope_validator(change_set)
                if not ok:
                    change_set.last_error = reason or "plan scope is stale"
                    change_set.state = ChangeSetState.INVALIDATED
                    self._release_locks(change_set)
                    decision = self.transaction_engine._deny(
                        change_set,
                        reason=change_set.last_error,
                        status="stale",
                    )
                    self._audit(
                        "change_set_modified",
                        change_set,
                        reason=decision.reason,
                        allowed=False,
                        metadata={"status": decision.status},
                    )
                    return decision
            decision = self.transaction_engine.apply(
                change_set,
                workspace_root=workspace_root,
                actor=actor,
                dirty_buffer_checker=dirty_buffer_checker,
            )
            if decision.allowed:
                change_set.state = ChangeSetState.APPLIED
                change_set.application_status = "applied"
                change_set.transaction_id = decision.transaction_id
                change_set.verification_status = "not_verified"
                change_set.rollback_status = "not_rolled_back"
                change_set.last_error = ""
            else:
                change_set.last_error = decision.reason
                if decision.status == "stale":
                    change_set.state = ChangeSetState.INVALIDATED
                    self._release_locks(change_set)
                elif decision.status == "rolled_back":
                    change_set.state = ChangeSetState.ROLLED_BACK
                    change_set.application_status = "rolled_back"
                    change_set.rollback_status = "rolled_back"
                    change_set.partial_failure = True
                    self._release_locks(change_set)
                elif decision.status in {"partial_failure", "manual_recovery_required"}:
                    change_set.state = (
                        ChangeSetState.MANUAL_RECOVERY_REQUIRED
                        if decision.requires_manual_recovery
                        else ChangeSetState.PARTIAL_FAILURE
                    )
                    change_set.partial_failure = True
                    change_set.rollback_status = "partial"
                    change_set.recovery_status = "manual_required"
                    self._release_locks(change_set)
                elif decision.status == "failed":
                    change_set.state = ChangeSetState.FAILED
                    self._release_locks(change_set)
                elif decision.status == "expired":
                    change_set.state = ChangeSetState.EXPIRED
                    self._release_locks(change_set)
            self._persist_or_restore_locked(change_set, snapshot)
            return decision

    def verify_change_set(
        self,
        change_set_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> TransactionDecision:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            snapshot = copy.deepcopy(change_set)
            decision = self.transaction_engine.verify(
                change_set,
                workspace_root=workspace_root,
                actor=actor,
            )
            if decision.allowed:
                change_set.state = ChangeSetState.VERIFIED
                change_set.verification_status = "verified"
                change_set.project_checks_status = "not_run"
                change_set.last_error = ""
                self._release_locks(change_set)
                self._audit(
                    "change_set_modified",
                    change_set,
                    reason="change set verified",
                    allowed=True,
                    metadata={"status": "verified"},
                )
            else:
                change_set.last_error = decision.reason
                if decision.status == "incomplete":
                    change_set.verification_status = "incomplete"
                elif decision.status == "failed":
                    change_set.state = ChangeSetState.FAILED
                    change_set.verification_status = "failed"
                elif decision.status == "invalid_state":
                    pass
            self._persist_or_restore_locked(change_set, snapshot)
            return decision

    def rollback_change_set(
        self,
        change_set_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> TransactionDecision:
        self._ensure_open()
        with self._lock:
            change_set = self._require(change_set_id)
            snapshot = copy.deepcopy(change_set)
            decision = self.transaction_engine.rollback(
                change_set,
                workspace_root=workspace_root,
                actor=actor,
            )
            if decision.allowed:
                change_set.state = ChangeSetState.ROLLED_BACK
                change_set.application_status = "rolled_back"
                change_set.rollback_status = "rolled_back"
                change_set.last_error = ""
                for item in change_set.included_files:
                    item.application_status = "rolled_back"
                self._release_locks(change_set)
            else:
                change_set.last_error = decision.reason
                if decision.status == "conflict":
                    change_set.state = ChangeSetState.MANUAL_RECOVERY_REQUIRED
                    change_set.rollback_status = "conflict"
                    change_set.recovery_status = "manual_required"
                    self._release_locks(change_set)
                elif decision.status in {"partial_failure", "failed"} and decision.requires_manual_recovery:
                    change_set.state = ChangeSetState.MANUAL_RECOVERY_REQUIRED
                    change_set.rollback_status = "partial" if decision.partial_failure else "failed"
                    change_set.recovery_status = "manual_required"
                    self._release_locks(change_set)
                elif decision.status == "backup_failed":
                    change_set.state = ChangeSetState.MANUAL_RECOVERY_REQUIRED
                    change_set.rollback_status = "failed"
                    change_set.recovery_status = "manual_required"
                    self._release_locks(change_set)
            self._persist_or_restore_locked(change_set, snapshot)
            return decision

    def recover_unfinished(
        self, *, workspace_root: Path | str | None = None
    ) -> list[TransactionRecoveryResult]:
        results = self.transaction_engine.recover_unfinished()
        with self._lock:
            snapshots: dict[str, ChangeSet] = {}
            for result in results:
                change_set = self._change_sets.get(result.change_set_id)
                if change_set is None:
                    continue
                snapshots.setdefault(
                    change_set.change_set_id, copy.deepcopy(change_set)
                )
                if workspace_root is not None and str(Path(workspace_root).resolve()) != change_set.workspace_id:
                    continue
                change_set.recovery_status = result.classification
                if result.classification == "all_files_replaced":
                    change_set.state = ChangeSetState.APPLIED
                    change_set.application_status = "applied"
                    change_set.transaction_id = result.transaction_id
                    change_set.verification_status = "not_verified"
                    for item in change_set.included_files:
                        item.application_status = "applied"
                    self._audit(
                        "change_set_modified",
                        change_set,
                        reason="recovered committed transaction",
                        allowed=True,
                        metadata={"classification": result.classification},
                    )
                elif result.classification in {"all_files_restored", "no_files_replaced"}:
                    change_set.state = (
                        ChangeSetState.ROLLED_BACK
                        if result.classification == "all_files_restored"
                        else ChangeSetState.FAILED
                    )
                    change_set.rollback_status = (
                        "rolled_back"
                        if result.classification == "all_files_restored"
                        else change_set.rollback_status
                    )
                    self._release_locks(change_set)
                else:
                    change_set.state = ChangeSetState.MANUAL_RECOVERY_REQUIRED
                    change_set.recovery_status = "manual_required"
                    if result.classification == "conflicting_user_content":
                        change_set.rollback_status = "conflict"
                    self._release_locks(change_set)
            try:
                self._persist_metadata_locked()
            except ProposalError:
                for change_set_id, snapshot in snapshots.items():
                    current = self._change_sets.get(change_set_id)
                    if current is not None:
                        current.__dict__.update(snapshot.__dict__)
                raise
        return results

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._persist_metadata()
            for change_set in self._change_sets.values():
                self._release_locks(change_set)
            self.transaction_engine.close()
            self._closed = True
