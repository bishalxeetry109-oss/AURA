"""Durable coding-workflow startup reconciliation and explicit resume validation.

This service never approves, applies, or retries filesystem operations. It reads
existing task/plan/change-set/transaction state and classifies what a user can
safely do next.
"""
from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class RecoveryClassification(StrEnum):
    RECOVERED = "recovered"
    RESUMABLE = "resumable"
    WAITING_FOR_USER = "waiting_for_user"
    STALE_WORKSPACE = "stale_workspace"
    STALE_PLAN = "stale_plan"
    STALE_EVIDENCE = "stale_evidence"
    TRANSACTION_INCOMPLETE = "transaction_incomplete"
    MANUAL_RECOVERY_REQUIRED = "manual_recovery_required"
    CORRUPT_RECORD = "corrupt_record"
    RECOVERY_FAILED = "recovery_failed"


@dataclass
class TaskRecoveryRecord:
    task_id: str
    title: str
    workspace_root: str
    last_state: str
    last_operation: str
    plan_id: str = ""
    plan_revision: int = 0
    change_set_id: str = ""
    proposal_status: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    classification: RecoveryClassification = RecoveryClassification.WAITING_FOR_USER
    warnings: list[str] = field(default_factory=list)
    required_action: str = ""
    resumable: bool = False
    details: str = ""
    change_set_recovery: dict[str, Any] = field(default_factory=dict)

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "title": self.title,
            "workspace_root": self.workspace_root,
            "last_state": self.last_state,
            "last_operation": self.last_operation,
            "plan_id": self.plan_id,
            "plan_revision": self.plan_revision,
            "change_set_id": self.change_set_id,
            "proposal_status": self.proposal_status,
            "steps": list(self.steps),
            "classification": self.classification.value,
            "warnings": list(self.warnings),
            "required_action": self.required_action,
            "resumable": self.resumable,
            "details": self.details,
            "change_set_recovery": dict(self.change_set_recovery),
        }


def _sha256_path(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class CodingRecoveryService:
    """Reconcile persisted workflow state with live workspace/transaction state."""

    def __init__(
        self,
        task_service: Any,
        plan_service: Any,
        change_set_service: Any,
        *,
        proposal_service: Any | None = None,
        session_validator: Callable[[str], bool] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.task_service = task_service
        self.plan_service = plan_service
        self.change_set_service = change_set_service
        self.proposal_service = proposal_service
        self._session_validator = session_validator
        self._lock = threading.RLock()
        self._recovered = False
        self._last_records: list[TaskRecoveryRecord] = []
        self._active_recovery_count = 0
        self._app_store = self._resolve_store()
        self._clock = clock

    def _resolve_store(self) -> Any | None:
        try:
            return self.change_set_service.transaction_engine.store
        except Exception:
            return None

    @property
    def last_records(self) -> list[TaskRecoveryRecord]:
        with self._lock:
            return list(self._last_records)

    def record_startup_failure(self, stage: str, message: str) -> TaskRecoveryRecord:
        record = TaskRecoveryRecord(
            task_id="",
            title=f"Startup recovery failed · {str(stage or 'workflow')}",
            workspace_root="",
            last_state="",
            last_operation="",
            classification=RecoveryClassification.RECOVERY_FAILED,
            warnings=[str(message or "unknown recovery failure")[:500]],
            required_action="Inspect startup recovery logs and restart KALI before continuing.",
            details=str(message or "unknown recovery failure")[:500],
        )
        with self._lock:
            self._last_records.insert(0, record)
        return record

    @property
    def recovered_change_sets(self) -> list[dict[str, Any]]:
        service = self.change_set_service
        getter = getattr(service, "recovery_records", None)
        if not callable(getter):
            return []
        try:
            return [
                record.to_safe_dict()
                for record in getter()
                if hasattr(record, "to_safe_dict")
            ]
        except Exception:
            return []

    def recover_on_startup(self) -> list[TaskRecoveryRecord]:
        """Idempotently classify persisted tasks; never applies or approves."""
        with self._lock:
            if self._recovered:
                return list(self._last_records)
            self._active_recovery_count += 1
        try:
            records: list[TaskRecoveryRecord] = []
            issue_records: list[TaskRecoveryRecord] = []
            reconcile = getattr(
                self.change_set_service, "reconcile_recovered_metadata", None
            )
            if callable(reconcile):
                try:
                    reconcile(
                        self.task_service,
                        self.plan_service,
                        self._session_validator,
                        actor="kali",
                    )
                except Exception as exc:
                    issue_records.append(
                        TaskRecoveryRecord(
                            task_id="",
                            title="ChangeSet recovery reconciliation failed",
                            workspace_root="",
                            last_state="",
                            last_operation="",
                            classification=RecoveryClassification.RECOVERY_FAILED,
                            warnings=[str(exc)],
                            required_action="Inspect ChangeSet metadata and recovery logs.",
                            details=str(exc),
                        )
                    )
            for issue in list(getattr(self.task_service, "recovery_issues", []) or []):
                issue_records.append(
                    TaskRecoveryRecord(
                        task_id="",
                        title="Corrupt coding task record",
                        workspace_root="",
                        last_state="",
                        last_operation="",
                        classification=RecoveryClassification.CORRUPT_RECORD,
                        warnings=[str(issue)],
                        required_action="Inspect the persisted workflow record.",
                        details=str(issue),
                    )
                )
            for issue in list(getattr(self.plan_service, "recovery_issues", []) or []):
                issue_records.append(
                    TaskRecoveryRecord(
                        task_id="",
                        title="Corrupt implementation plan record",
                        workspace_root="",
                        last_state="",
                        last_operation="",
                        classification=RecoveryClassification.CORRUPT_RECORD,
                        warnings=[str(issue)],
                        required_action="Inspect the persisted workflow record.",
                        details=str(issue),
                    )
                )
            for issue in list(
                getattr(self.change_set_service, "recovery_issues", []) or []
            ):
                issue_records.append(
                    TaskRecoveryRecord(
                        task_id="",
                        title="Corrupt ChangeSet recovery record",
                        workspace_root="",
                        last_state="",
                        last_operation="",
                        classification=RecoveryClassification.CORRUPT_RECORD,
                        warnings=[str(issue)],
                        required_action="Inspect the persisted workflow record.",
                        details=str(issue),
                    )
                )
            records.extend(issue_records)
            known_task_ids = {
                str(getattr(task, "task_id", "") or "")
                for task in self.task_service.list_tasks()
            }
            for task in self.task_service.list_tasks():
                records.append(self._classify_task(task))
            get_recovered_records = getattr(
                self.change_set_service, "recovery_records", None
            )
            if callable(get_recovered_records):
                try:
                    recovered_records = list(get_recovered_records())
                except Exception:
                    recovered_records = []
                for recovered in recovered_records:
                    task_id = str(getattr(recovered, "task_id", "") or "")
                    if task_id and task_id in known_task_ids:
                        continue
                    records.append(
                        self._orphan_recovered_change_set_record(recovered)
                    )
            with self._lock:
                self._last_records = records
                self._recovered = True
            return list(records)
        except Exception as exc:
            failed = TaskRecoveryRecord(
                task_id="",
                title="Recovery failed",
                workspace_root="",
                last_state="",
                last_operation="",
                classification=RecoveryClassification.RECOVERY_FAILED,
                warnings=[str(exc)],
                required_action="Restart KALI or inspect recovery logs.",
                details=str(exc),
            )
            with self._lock:
                self._last_records = [failed]
            return [failed]
        finally:
            with self._lock:
                self._active_recovery_count -= 1

    def _classify_task(self, task: Any) -> TaskRecoveryRecord:
        task_state = str(
            getattr(getattr(task, "state", ""), "value", getattr(task, "state", ""))
        )
        title = str(getattr(task, "title", "") or "Untitled coding task")
        workspace = str(getattr(task, "workspace_root", "") or "")
        record = TaskRecoveryRecord(
            task_id=str(getattr(task, "task_id", "") or ""),
            title=title,
            workspace_root=workspace,
            last_state=task_state,
            last_operation=str(getattr(task, "last_operation", "") or task_state),
            plan_id=str(getattr(task, "plan_id", "") or ""),
            plan_revision=int(getattr(task, "plan_revision", 0) or 0),
            change_set_id=str(getattr(task, "change_set_id", "") or ""),
        )
        if not workspace or not Path(workspace).is_dir():
            record.classification = RecoveryClassification.STALE_WORKSPACE
            record.warnings.append("Task workspace is missing or no longer accessible.")
            record.required_action = "Re-select a valid workspace; this task cannot resume."
            return record
        if self.change_set_service is not None:
            change_set_id = record.change_set_id
            executable = None
            if change_set_id:
                try:
                    executable = self.change_set_service.get(change_set_id)
                except Exception:
                    executable = None
            if executable is None:
                recovered = None
                getter = getattr(self.change_set_service, "get_recovered", None)
                if change_set_id and callable(getter):
                    recovered = getter(change_set_id)
                if recovered is None:
                    records_getter = getattr(
                        self.change_set_service, "recovery_records", None
                    )
                    if callable(records_getter):
                        try:
                            recovered = next(
                                (
                                    item
                                    for item in records_getter()
                                    if str(getattr(item, "task_id", "") or "")
                                    == record.task_id
                                ),
                                None,
                            )
                        except Exception:
                            recovered = None
                if recovered is not None:
                    return self._apply_recovered_change_set_classification(
                        record, recovered
                    )
        if task_state in {
            "completed",
            "cancelled",
            "failed",
            "rejected",
            "plan_rejected",
        }:
            record.classification = RecoveryClassification.RECOVERED
            record.details = "Terminal task state was preserved."
            return record
        if self._session_validator is not None:
            session_id = str(getattr(task, "session_id", "") or "")
            valid = False
            if session_id:
                try:
                    valid = bool(self._session_validator(session_id))
                except Exception:
                    valid = False
            if not valid:
                record.classification = RecoveryClassification.WAITING_FOR_USER
                record.warnings.append(
                    "ACP session reference is missing or no longer active; a fresh session is required."
                )
                record.required_action = (
                    "Start a new task session and explicitly resume after revalidation."
                )
                return record
        plan = self.plan_service.get(record.plan_id) if record.plan_id else None
        if plan is None and not record.plan_id:
            candidate = self.plan_service.current_for_task(
                str(getattr(task, "task_id", "") or "")
            )
            if candidate is not None:
                plan = candidate
                record.plan_id = candidate.plan_id
                record.plan_revision = candidate.revision
        if record.plan_id and plan is None:
            record.classification = RecoveryClassification.CORRUPT_RECORD
            record.warnings.append("Task references an implementation plan that is not stored.")
            record.required_action = "Mark the task abandoned or regenerate a plan."
            return record
        if plan is None:
            record.steps = []
        else:
            record.steps = [
                {
                    "step_id": step.step_id,
                    "status": step.status.value,
                    "description": step.description,
                }
                for step in plan.steps
            ]
            if plan.revision != record.plan_revision:
                record.classification = RecoveryClassification.STALE_PLAN
                record.warnings.append(
                    "Task references a plan revision that is no longer current."
                )
                record.required_action = "Revalidate the plan before continuing."
                return record
            if plan.validation_status.value == "stale":
                record.classification = RecoveryClassification.STALE_PLAN
                record.warnings.append("Implementation plan is stale after a workspace change.")
                record.required_action = "Revalidate plan and scope or regenerate the plan."
                return record
            missing = [
                path
                for path in plan.files_to_inspect
                if not self._relative_exists(workspace, path)
            ]
            if missing:
                record.classification = RecoveryClassification.STALE_EVIDENCE
                record.warnings.append(
                    "Inspected evidence files are missing: " + ", ".join(missing)
                )
                record.required_action = "Revalidate workspace evidence or regenerate the plan."
                return record
        change_set = (
            self.change_set_service.get(record.change_set_id)
            if record.change_set_id and self.change_set_service is not None
            else None
        )
        recovered = None
        if change_set is None and record.change_set_id and self.change_set_service is not None:
            getter = getattr(self.change_set_service, "get_recovered", None)
            if callable(getter):
                recovered = getter(record.change_set_id)
        if recovered is None and change_set is None and self.change_set_service is not None:
            records_getter = getattr(self.change_set_service, "recovery_records", None)
            if callable(records_getter):
                try:
                    for candidate in records_getter():
                        if str(getattr(candidate, "task_id", "") or "") == record.task_id:
                            recovered = candidate
                            record.change_set_id = str(
                                getattr(candidate, "change_set_id", "") or ""
                            )
                            record.proposal_status = str(
                                getattr(candidate, "state", "") or ""
                            )
                            break
                except Exception:
                    recovered = None
        if recovered is not None:
            return self._apply_recovered_change_set_classification(record, recovered)
        if record.change_set_id and change_set is None:
            record.classification = RecoveryClassification.CORRUPT_RECORD
            record.warnings.append("Task references a change set that is not stored.")
            record.required_action = "Inspect persisted workflow state."
            return record
        if change_set is not None:
            record.proposal_status = str(
                getattr(
                    getattr(change_set, "state", ""),
                    "value",
                    getattr(change_set, "state", ""),
                )
            )
            change_workspace = str(getattr(change_set, "workspace_root", "") or "")
            if change_workspace and str(Path(change_workspace).resolve()) != str(
                Path(workspace).resolve()
            ):
                record.classification = RecoveryClassification.STALE_WORKSPACE
                record.warnings.append("Change set belongs to a different workspace.")
                record.required_action = "Do not apply this change set in the current workspace."
                return record
            tx = self._find_transaction(record.change_set_id)
            if tx is not None:
                tx_state = str(getattr(tx, "state", "") or "")
                if tx_state in {
                    "preparing",
                    "prepared",
                    "applying",
                    "rolling_back",
                    "manual_recovery_required",
                    "partial_failure",
                }:
                    record.classification = (
                        RecoveryClassification.MANUAL_RECOVERY_REQUIRED
                        if tx_state in {"manual_recovery_required", "partial_failure"}
                        else RecoveryClassification.TRANSACTION_INCOMPLETE
                    )
                    record.warnings.append(
                        f"File transaction is in an incomplete state: {tx_state}"
                    )
                    record.required_action = "Open transaction recovery before any further work."
                    return record
            state_value = record.proposal_status
            if state_value in {"applied", "verified"}:
                record.classification = RecoveryClassification.RECOVERED
                record.details = "Applied/verified change set was reconciled from durable state."
                return record
            if state_value in {"ready_for_review", "reviewed", "approved"}:
                record.classification = RecoveryClassification.WAITING_FOR_USER
                record.required_action = (
                    "Review or approve the proposal; startup never approves or applies it."
                )
                return record
            if state_value in {"failed", "partial_failure", "manual_recovery_required"}:
                record.classification = RecoveryClassification.MANUAL_RECOVERY_REQUIRED
                record.required_action = "Open transaction recovery."
                return record
            stale_target = self._stale_change_set_target(change_set, workspace)
            if stale_target:
                record.classification = RecoveryClassification.STALE_EVIDENCE
                record.warnings.append(
                    "Target file changed after proposal generation: " + stale_target
                )
                record.required_action = "Regenerate the proposal; do not apply stale content."
                return record
            if state_value in {"rejected", "expired", "invalidated", "rolled_back"}:
                record.classification = RecoveryClassification.RESUMABLE
                record.required_action = "Regenerate a plan or proposal after review."
                record.resumable = True
                return record
        if task_state in {
            "plan_generating",
            "plan_validating",
            "inspecting",
            "planning",
            "generating_changes",
            "validating_proposal",
            "created",
            "queued",
        }:
            record.classification = RecoveryClassification.RESUMABLE
            record.required_action = "Revalidate workspace and explicitly resume analysis."
            record.resumable = True
            return record
        if task_state in {"waiting_for_plan_review", "plan_revision_requested"}:
            record.classification = RecoveryClassification.WAITING_FOR_USER
            record.required_action = "Review or revise the implementation plan."
            return record
        if task_state in {"plan_accepted", "plan_rejected"} and change_set is None:
            record.classification = (
                RecoveryClassification.WAITING_FOR_USER
                if task_state == "plan_accepted"
                else RecoveryClassification.RESUMABLE
            )
            record.required_action = (
                "Explicitly continue to proposal generation."
                if task_state == "plan_accepted"
                else "Regenerate or revise the implementation plan."
            )
            record.resumable = task_state == "plan_accepted"
            return record
        if task_state in {
            "waiting_for_review",
            "waiting_for_approval",
            "applying",
            "verifying",
            "recovery_required",
        }:
            record.classification = RecoveryClassification.WAITING_FOR_USER
            record.required_action = "Review the proposal or open transaction recovery."
            return record
        if task_state in {"completed", "cancelled", "failed", "rejected", "plan_rejected"}:
            record.classification = RecoveryClassification.RECOVERED
            record.details = "Terminal task state was preserved."
            return record
        record.classification = RecoveryClassification.WAITING_FOR_USER
        record.required_action = "Inspect recovery details."
        return record

    def _orphan_recovered_change_set_record(
        self, recovered: Any
    ) -> TaskRecoveryRecord:
        safe = (
            recovered.to_safe_dict()
            if hasattr(recovered, "to_safe_dict")
            else {}
        )
        record = TaskRecoveryRecord(
            task_id=str(getattr(recovered, "task_id", "") or ""),
            title="Recovered ChangeSet metadata",
            workspace_root=str(getattr(recovered, "workspace_root", "") or ""),
            last_state="",
            last_operation="",
            change_set_id=str(getattr(recovered, "change_set_id", "") or ""),
            proposal_status=str(getattr(recovered, "state", "") or ""),
            classification=RecoveryClassification.CORRUPT_RECORD,
            required_action=str(
                getattr(recovered, "user_action", "")
                or "Inspect recovered ChangeSet metadata; no files were modified."
            ),
            details="Recovered ChangeSet metadata has no matching coding task record.",
            change_set_recovery=safe,
        )
        return self._apply_recovered_change_set_classification(record, recovered)

    def _apply_recovered_change_set_classification(
        self, record: TaskRecoveryRecord, recovered: Any
    ) -> TaskRecoveryRecord:
        from aura.core.change_sets import ChangeSetRecoveryClassification

        classification = str(
            getattr(recovered, "recovery_classification", "") or ""
        )
        record.change_set_id = str(
            getattr(recovered, "change_set_id", "") or record.change_set_id
        )
        record.proposal_status = str(
            getattr(recovered, "state", "") or record.proposal_status
        )
        if hasattr(recovered, "to_safe_dict"):
            record.change_set_recovery = recovered.to_safe_dict()
        C = ChangeSetRecoveryClassification
        mapping = {
            C.RECOVERED_APPLIED.value: RecoveryClassification.RECOVERED,
            C.RECOVERED_COMPLETED.value: RecoveryClassification.RECOVERED,
            C.NEEDS_USER_REVIEW.value: RecoveryClassification.WAITING_FOR_USER,
            C.NEEDS_REGENERATION.value: RecoveryClassification.WAITING_FOR_USER,
            C.STALE_SOURCE.value: RecoveryClassification.STALE_EVIDENCE,
            C.STALE_PLAN.value: RecoveryClassification.STALE_PLAN,
            C.STALE_WORKSPACE.value: RecoveryClassification.STALE_WORKSPACE,
            C.SESSION_INVALIDATED.value: RecoveryClassification.WAITING_FOR_USER,
            C.TRANSACTION_INCOMPLETE.value: (
                RecoveryClassification.TRANSACTION_INCOMPLETE
            ),
            C.ROLLBACK_REQUIRED.value: RecoveryClassification.MANUAL_RECOVERY_REQUIRED,
            C.MANUAL_RECOVERY_REQUIRED.value: (
                RecoveryClassification.MANUAL_RECOVERY_REQUIRED
            ),
            C.CORRUPT_RECORD.value: RecoveryClassification.CORRUPT_RECORD,
        }
        record.classification = mapping.get(
            classification, RecoveryClassification.WAITING_FOR_USER
        )
        record.required_action = str(
            getattr(recovered, "user_action", "") or "Inspect recovered ChangeSet metadata."
        )
        historical = getattr(recovered, "historical_state", "") or getattr(
            recovered, "state", ""
        )
        record.details = (
            f"Recovered ChangeSet metadata: {classification or 'unclassified'}; "
            f"historical state={historical}; no file content was restored."
        )
        if getattr(recovered, "requires_reapproval", False):
            record.warnings.append(
                "Historical approval is retained for audit but is not current execution authority."
            )
        record.resumable = False
        return record

    @staticmethod
    def _relative_exists(workspace: str, relative: str) -> bool:
        try:
            root = Path(workspace).resolve()
            target = (root / relative).resolve()
            target.relative_to(root)
            return target.is_file()
        except (OSError, ValueError):
            return False

    def _find_transaction(self, change_set_id: str) -> Any | None:
        store = self._app_store
        if store is None:
            return None
        try:
            return store.find_transaction_for_change_set(change_set_id)
        except Exception:
            return None

    def _stale_change_set_target(self, change_set: Any, workspace: str) -> str:
        root = Path(workspace).resolve()
        for item in list(getattr(change_set, "files", []) or []):
            if not getattr(item, "included", True):
                continue
            original_hash = str(getattr(item, "original_hash", "") or "")
            if not original_hash:
                continue
            relative = str(getattr(item, "file_path", "") or "")
            try:
                target = (root / relative).resolve()
                target.relative_to(root)
                if not target.is_file() or _sha256_path(target) != original_hash:
                    return relative
            except (OSError, ValueError):
                return relative or "unknown"
        return ""

    def revalidate_workspace(self, task_id: str) -> tuple[bool, str]:
        task = self.task_service.get(str(task_id or ""))
        if task is None:
            return False, "Unknown coding task"
        workspace = str(getattr(task, "workspace_root", "") or "")
        if not workspace or not Path(workspace).is_dir():
            return False, "Task workspace is missing"
        return True, "Workspace is available"

    def revalidate_plan_scope(self, task_id: str) -> tuple[bool, str]:
        task = self.task_service.get(str(task_id or ""))
        if task is None:
            return False, "Unknown coding task"
        ok, message = self.revalidate_workspace(task_id)
        if not ok:
            return ok, message
        plan = self.plan_service.get(str(getattr(task, "plan_id", "") or ""))
        if plan is None:
            return False, "No implementation plan is associated with this task"
        if plan.revision != int(getattr(task, "plan_revision", 0) or 0):
            return False, "Task references an outdated plan revision"
        if plan.validation_status.value != "valid":
            return False, "Implementation plan is no longer valid"
        if plan.user_decision.value != "accepted" or plan.decision_actor != "user":
            return False, "Implementation plan is not accepted by the user"
        missing = [
            path
            for path in plan.files_to_inspect
            if not self._relative_exists(str(task.workspace_root), path)
        ]
        if missing:
            return False, "Evidence files are missing: " + ", ".join(missing)
        return True, "Plan revision and scope are current"

    def continuation_allowed(self, task_id: str) -> tuple[bool, str]:
        task = self.task_service.get(str(task_id or ""))
        if task is None:
            return False, "Unknown coding task"
        ok, message = self.revalidate_workspace(task_id)
        if not ok:
            return False, message
        change_set = (
            self.change_set_service.get(str(getattr(task, "change_set_id", "") or ""))
            if getattr(task, "change_set_id", "") and self.change_set_service is not None
            else None
        )
        if change_set is not None:
            validate = getattr(self.change_set_service, "validate_current", None)
            if callable(validate):
                ok, message = validate(change_set.change_set_id)
                if not ok:
                    return False, message or "Change set is stale"
            stale = self._stale_change_set_target(change_set, str(task.workspace_root))
            if stale:
                return False, f"Source file changed: {stale}"
        elif self.change_set_service is not None:
            recovered = None
            getter = getattr(self.change_set_service, "get_recovered", None)
            if getattr(task, "change_set_id", "") and callable(getter):
                recovered = getter(task.change_set_id)
            if recovered is None:
                records_getter = getattr(
                    self.change_set_service, "recovery_records", None
                )
                if callable(records_getter):
                    try:
                        recovered = next(
                            (
                                item
                                for item in records_getter()
                                if str(getattr(item, "task_id", "") or "")
                                == str(task.task_id)
                            ),
                            None,
                        )
                    except Exception:
                        recovered = None
            if recovered is not None:
                classification = str(
                    getattr(recovered, "recovery_classification", "") or ""
                )
                if classification not in {"recovered_applied", "recovered_completed"}:
                    return (
                        False,
                        "Recovered ChangeSet metadata requires explicit user review "
                        "or fresh proposal regeneration",
                    )
        if getattr(task, "plan_id", ""):
            ok, message = self.revalidate_plan_scope(task_id)
            if not ok:
                return False, message
        return True, "Explicit continuation prerequisites are satisfied"

    def resume_analysis(self, task_id: str, *, actor: str = "user") -> tuple[bool, str]:
        if actor != "user":
            return False, "Only an explicit user action may resume coding work"
        ok, message = self.continuation_allowed(task_id)
        if not ok:
            return False, message
        return True, "Prerequisites validated; no prompt was replayed automatically"

    def build_continuation_context(self, task_id: str) -> dict[str, Any] | None:
        from aura.core.acp_session_registry import build_continuation_context

        task = self.task_service.get(str(task_id or ""))
        if task is None:
            return None
        plan = (
            self.plan_service.get(str(getattr(task, "plan_id", "") or ""))
            if getattr(task, "plan_id", "")
            else None
        )
        change_set = (
            self.change_set_service.get(str(getattr(task, "change_set_id", "") or ""))
            if getattr(task, "change_set_id", "") and self.change_set_service is not None
            else None
        )
        recovery = next(
            (
                record
                for record in self.last_records
                if getattr(record, "task_id", "") == str(task_id or "")
            ),
            None,
        )
        return build_continuation_context(task, plan, change_set, recovery)

    def prepare_continuation(
        self,
        task_id: str,
        registry: Any,
        *,
        actor: str = "user",
        conversation_id: str = "",
        model: str = "",
    ) -> tuple[bool, str, Any, dict[str, Any] | None]:
        if actor != "user":
            return False, "Only an explicit user action may continue coding work", None, None
        ok, message = self.continuation_allowed(task_id)
        if not ok:
            return False, message, None, None
        task = self.task_service.get(str(task_id or ""))
        workspace = str(getattr(task, "workspace_root", "") or "")
        if registry is not None:
            for active in registry.list_active():
                if active.workspace_root == str(Path(workspace).resolve()) and active.task_id != str(task_id or ""):
                    return (
                        False,
                        "Conflicting active ACP session owns this workspace",
                        None,
                        None,
                    )
            try:
                registration = registry.begin_continuation(
                    task_id=str(task_id or ""),
                    workspace_root=workspace,
                    actor=actor,
                    conversation_id=conversation_id,
                    model=model,
                )
            except Exception as exc:
                return False, str(exc), None, None
        else:
            registration = None
        context = self.build_continuation_context(task_id)
        return True, "Continuation session prepared; no prompt was replayed automatically", registration, context

    def mark_task_abandoned(self, task_id: str, *, actor: str = "user") -> Any:
        if actor != "user":
            raise PermissionError("Only a user may abandon a coding task")
        return self.task_service.cancel(
            str(task_id), "abandoned during recovery review"
        )
