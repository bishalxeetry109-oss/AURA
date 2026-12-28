"""Workspace arbitration reconciliation and observability across existing services."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any


class CoordinationRecoveryClass(StrEnum):
    HEALTHY = "healthy"
    RECOVERED = "recovered"
    WAITING = "waiting"
    CONFLICT = "conflict"
    STALE_OWNERSHIP = "stale_ownership"
    OWNER_INVALID = "owner_invalid"
    RECOVERY_REQUIRED = "recovery_required"


@dataclass
class CoordinationIssue:
    category: str
    classification: CoordinationRecoveryClass
    task_id: str = ""
    session_registration_id: str = ""
    workspace_root: str = ""
    reason: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "classification": self.classification.value,
            "task_id": self.task_id,
            "session_registration_id": self.session_registration_id,
            "workspace_root": self.workspace_root,
            "reason": self.reason,
        }


class WorkspaceCoordinationService:
    """Reconcile existing coordinator, session registry and durable task state."""

    def __init__(
        self,
        coordinator: Any,
        session_registry: Any,
        task_service: Any,
        recovery_service: Any | None = None,
    ) -> None:
        self.coordinator = coordinator
        self.session_registry = session_registry
        self.task_service = task_service
        self.recovery_service = recovery_service
        self._lock = threading.RLock()
        self._last_issues: list[CoordinationIssue] = []
        self._reconciled = False

    @property
    def last_issues(self) -> list[CoordinationIssue]:
        with self._lock:
            return list(self._last_issues)

    def reconcile(self) -> list[CoordinationIssue]:
        """Idempotent ownership reconciliation; never applies or rolls back."""
        with self._lock:
            issues: list[CoordinationIssue] = []
            snapshot = self.coordinator.coordination_snapshot()
            active_tasks = {
                str(task.get("task_id")): task
                for task in snapshot.get("active_tasks", [])
                if isinstance(task, dict)
            }
            leases = [
                item
                for item in snapshot.get("workspace_leases", [])
                if isinstance(item, dict)
            ]
            for lease in leases:
                task_id = str(lease.get("task_id") or "")
                workspace = str(lease.get("workspace_root") or "")
                if workspace and not Path(workspace).exists():
                    issues.append(
                        CoordinationIssue(
                            category="stale_workspace_ownership",
                            classification=CoordinationRecoveryClass.STALE_OWNERSHIP,
                            task_id=task_id,
                            workspace_root=workspace,
                            reason="workspace lease points at a missing workspace",
                        )
                    )
                    continue
                registration = self.session_registry.latest_for_task(task_id)
                if registration is None:
                    issues.append(
                        CoordinationIssue(
                            category="missing_session_registration",
                            classification=CoordinationRecoveryClass.RECOVERY_REQUIRED,
                            task_id=task_id,
                            workspace_root=workspace,
                            reason="active workspace lease has no ACP session registration",
                        )
                    )
                    continue
                if not registration.valid or registration.state.value in {
                    "terminated",
                    "invalidated",
                    "failed",
                    "unknown",
                }:
                    task = self.task_service.get(task_id)
                    task_state = str(
                        getattr(
                            getattr(task, "state", ""),
                            "value",
                            getattr(task, "state", ""),
                        )
                    )
                    if task is not None and task_state in {
                        "completed",
                        "cancelled",
                        "failed",
                        "rejected",
                        "plan_rejected",
                    }:
                        self.coordinator.release_arbitration(
                            task_id,
                            state="released",
                            reason="invalidated session owner reconciled",
                        )
                        issues.append(
                            CoordinationIssue(
                                category="invalidated_session_lock",
                                classification=CoordinationRecoveryClass.RECOVERED,
                                task_id=task_id,
                                session_registration_id=registration.registration_id,
                                workspace_root=workspace,
                                reason="released ownership for terminal task with invalidated session",
                            )
                        )
                    else:
                        issues.append(
                            CoordinationIssue(
                                category="invalidated_session_retained_lock",
                                classification=CoordinationRecoveryClass.RECOVERY_REQUIRED,
                                task_id=task_id,
                                session_registration_id=registration.registration_id,
                                workspace_root=workspace,
                                reason="active task still holds a lock after session invalidation",
                            )
                        )
            for task in self.task_service.list_tasks():
                task_state = str(
                    getattr(
                        getattr(task, "state", ""),
                        "value",
                        getattr(task, "state", ""),
                    )
                )
                if task_state in {"cancelled", "failed", "rejected", "plan_rejected"}:
                    if str(task.task_id) in active_tasks:
                        self.coordinator.release_arbitration(
                            str(task.task_id),
                            state="cancelled",
                            reason="terminal task still owned workspace resources",
                        )
                        issues.append(
                            CoordinationIssue(
                                category="worker_running_after_cancellation",
                                classification=CoordinationRecoveryClass.RECOVERED,
                                task_id=str(task.task_id),
                                workspace_root=str(task.workspace_root or ""),
                                reason="released coordinator ownership for terminal task",
                            )
                        )
                registration = self.session_registry.latest_for_task(str(task.task_id))
                if (
                    registration is not None
                    and registration.valid
                    and registration.task_id
                    and registration.task_id != str(task.task_id)
                ):
                    issues.append(
                        CoordinationIssue(
                            category="session_task_mismatch",
                            classification=CoordinationRecoveryClass.OWNER_INVALID,
                            task_id=str(task.task_id),
                            session_registration_id=registration.registration_id,
                            reason="session registration references a different task",
                        )
                    )
            for path, owners in (snapshot.get("orphaned_locks") or {}).items():
                issues.append(
                    CoordinationIssue(
                        category="orphaned_lock",
                        classification=CoordinationRecoveryClass.RECOVERY_REQUIRED,
                        reason="lock has no active owner: "
                        + str(path)
                        + " ("
                        + ", ".join(owners)
                        + ")",
                    )
                )
            for request in self.coordinator.queue_entries():
                if request.state.value in {"queued", "waiting_for_lock"}:
                    issues.append(
                        CoordinationIssue(
                            category="queued_task",
                            classification=CoordinationRecoveryClass.WAITING,
                            task_id=request.task_id,
                            workspace_root=request.workspace_root,
                            reason=request.reason,
                        )
                    )
            for issue in issues:
                self.coordinator.record_coordination_event(
                    task_id=issue.task_id,
                    workspace_id=issue.workspace_root,
                    session_registration_id=issue.session_registration_id,
                    category=f"reconciliation:{issue.category}",
                    outcome=issue.classification.value,
                    reason=issue.reason,
                )
            self._last_issues = issues
            self._reconciled = True
            return list(issues)

    def retry_arbitration(self, task_id: str = "") -> list[Any]:
        if task_id:
            result = self.coordinator.retry_arbitration(task_id)
            return [result]
        return self.coordinator.process_arbitration_queue()

    def cancel_queued_task(self, task_id: str, *, actor: str = "user") -> bool:
        if actor != "user":
            return False
        changed = self.coordinator.cancel_queued_task(task_id)
        if changed:
            try:
                task = self.task_service.get(task_id)
                if task is not None:
                    self.task_service.cancel(task_id, "cancelled while queued")
            except Exception:
                pass
        return changed

    def cancel_active_task(self, task_id: str, *, actor: str = "user") -> bool:
        if actor != "user":
            return False
        changed = self.coordinator.cancel_active_task(task_id)
        if changed:
            try:
                task = self.task_service.get(task_id)
                if task is not None:
                    self.task_service.cancel(task_id, "cancelled by user")
            except Exception:
                pass
        return changed

    def snapshot(self) -> dict[str, Any]:
        snapshot = self.coordinator.coordination_snapshot()
        snapshot["issues"] = [issue.to_safe_dict() for issue in self.last_issues]
        snapshot["sessions"] = [
            item.to_safe_dict() for item in self.session_registry.list_registrations()[:50]
        ]
        snapshot["recovery"] = (
            [record.to_safe_dict() for record in self.recovery_service.last_records]
            if self.recovery_service is not None
            else []
        )
        return snapshot

    def wait_for_user_actions(self) -> list[dict[str, Any]]:
        return [
            issue.to_safe_dict()
            for issue in self.last_issues
            if issue.classification
            in {
                CoordinationRecoveryClass.WAITING,
                CoordinationRecoveryClass.RECOVERY_REQUIRED,
                CoordinationRecoveryClass.CONFLICT,
                CoordinationRecoveryClass.STALE_OWNERSHIP,
            }
        ]
