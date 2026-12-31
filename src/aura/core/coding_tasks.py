"""Controlled coding-task lifecycle linked to proposals and change sets.

This service is a state machine over existing KILO/KALI execution. It does not
run workers, write files or approve changes; it only tracks the task identity,
workspace/conversation/session association and the validated transition path
through proposal review and KALI's existing transaction engine.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class CodingTaskState(StrEnum):
    CREATED = "created"
    QUEUED = "queued"
    INSPECTING = "inspecting"
    PLANNING = "planning"
    PLAN_GENERATING = "plan_generating"
    PLAN_VALIDATING = "plan_validating"
    WAITING_FOR_PLAN_REVIEW = "waiting_for_plan_review"
    PLAN_ACCEPTED = "plan_accepted"
    PLAN_REJECTED = "plan_rejected"
    PLAN_REVISION_REQUESTED = "plan_revision_requested"
    GENERATING_CHANGES = "generating_changes"
    VALIDATING_PROPOSAL = "validating_proposal"
    WAITING_FOR_REVIEW = "waiting_for_review"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    APPLYING = "applying"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    FAILED = "failed"
    RECOVERY_REQUIRED = "recovery_required"


class CodingTaskError(RuntimeError):
    """Base error for coding-task lifecycle operations."""


class CodingTaskWorkspaceMismatch(CodingTaskError):
    """The task is not associated with the requested workspace."""


class InvalidCodingTaskTransition(CodingTaskError):
    """A coding task transition is not permitted from its current state."""


class DuplicateCodingTaskChangeSet(CodingTaskError):
    """A task already owns a different change set."""


_PENDING_STATES = {
    CodingTaskState.CREATED,
    CodingTaskState.QUEUED,
    CodingTaskState.INSPECTING,
    CodingTaskState.PLANNING,
    CodingTaskState.PLAN_GENERATING,
    CodingTaskState.PLAN_VALIDATING,
    CodingTaskState.WAITING_FOR_PLAN_REVIEW,
    CodingTaskState.PLAN_ACCEPTED,
    CodingTaskState.PLAN_REVISION_REQUESTED,
    CodingTaskState.GENERATING_CHANGES,
    CodingTaskState.VALIDATING_PROPOSAL,
    CodingTaskState.WAITING_FOR_REVIEW,
    CodingTaskState.WAITING_FOR_APPROVAL,
    CodingTaskState.APPLYING,
    CodingTaskState.VERIFYING,
}

_TERMINAL_STATES = {
    CodingTaskState.COMPLETED,
    CodingTaskState.REJECTED,
    CodingTaskState.PLAN_REJECTED,
    CodingTaskState.CANCELLED,
    CodingTaskState.FAILED,
    CodingTaskState.RECOVERY_REQUIRED,
}

_ALLOWED_TRANSITIONS: dict[CodingTaskState, set[CodingTaskState]] = {
    CodingTaskState.CREATED: {CodingTaskState.QUEUED, CodingTaskState.INSPECTING},
    CodingTaskState.QUEUED: {CodingTaskState.INSPECTING},
    CodingTaskState.INSPECTING: {CodingTaskState.PLANNING},
    CodingTaskState.PLANNING: {
        CodingTaskState.PLAN_GENERATING,
        CodingTaskState.GENERATING_CHANGES,
    },
    CodingTaskState.PLAN_GENERATING: {CodingTaskState.PLAN_VALIDATING},
    CodingTaskState.PLAN_VALIDATING: {CodingTaskState.WAITING_FOR_PLAN_REVIEW},
    CodingTaskState.WAITING_FOR_PLAN_REVIEW: {
        CodingTaskState.PLAN_ACCEPTED,
        CodingTaskState.PLAN_REJECTED,
        CodingTaskState.PLAN_REVISION_REQUESTED,
    },
    CodingTaskState.PLAN_REVISION_REQUESTED: {CodingTaskState.PLAN_GENERATING},
    CodingTaskState.PLAN_ACCEPTED: {
        CodingTaskState.GENERATING_CHANGES,
        CodingTaskState.PLAN_REVISION_REQUESTED,
    },
    CodingTaskState.PLAN_REJECTED: set(),
    CodingTaskState.GENERATING_CHANGES: {CodingTaskState.VALIDATING_PROPOSAL},
    CodingTaskState.VALIDATING_PROPOSAL: {CodingTaskState.WAITING_FOR_REVIEW},
    CodingTaskState.WAITING_FOR_REVIEW: {
        CodingTaskState.WAITING_FOR_APPROVAL,
        CodingTaskState.APPLYING,
        CodingTaskState.REJECTED,
    },
    CodingTaskState.WAITING_FOR_APPROVAL: {
        CodingTaskState.APPLYING,
        CodingTaskState.REJECTED,
    },
    CodingTaskState.APPLYING: {
        CodingTaskState.VERIFYING,
        CodingTaskState.FAILED,
        CodingTaskState.RECOVERY_REQUIRED,
    },
    CodingTaskState.VERIFYING: {
        CodingTaskState.COMPLETED,
        CodingTaskState.FAILED,
        CodingTaskState.RECOVERY_REQUIRED,
    },
    CodingTaskState.COMPLETED: set(),
    CodingTaskState.REJECTED: set(),
    CodingTaskState.CANCELLED: set(),
    CodingTaskState.FAILED: set(),
    CodingTaskState.RECOVERY_REQUIRED: {CodingTaskState.COMPLETED},
}


def _resolved(root: str | Path | None) -> str:
    if root is None:
        return ""
    try:
        return str(Path(root).resolve())
    except OSError:
        return str(root)


@dataclass
class CodingTask:
    task_id: str
    workspace_root: str
    conversation_id: str = ""
    session_id: str = ""
    title: str = ""
    request_summary: str = ""
    state: CodingTaskState = CodingTaskState.CREATED
    change_set_id: str = ""
    change_set_ids: list[str] = field(default_factory=list)
    plan_id: str = ""
    plan_revision: int = 0
    error: str = ""
    recovery_status: str = ""
    last_operation: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    transitions: list[str] = field(default_factory=list)

    def touch(self, state: CodingTaskState) -> None:
        self.state = state
        self.updated_at = time.time()
        self.last_operation = state.value
        self.transitions.append(state.value)
        if len(self.transitions) > 50:
            del self.transitions[:-50]

    def to_persisted_dict(self) -> dict[str, Any]:
        return {
            **self.to_safe_dict(),
            "recovery_status": self.recovery_status,
            "last_operation": self.last_operation,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_persisted_dict(cls, raw: dict[str, Any]) -> CodingTask:
        if not isinstance(raw, dict):
            raise CodingTaskError("Persisted coding task must be an object")
        task_id = str(raw.get("task_id") or "").strip()
        workspace_root = str(raw.get("workspace_root") or "").strip()
        if not task_id or not workspace_root:
            raise CodingTaskError("Persisted coding task lacks identity")
        task = cls(
            task_id=task_id,
            workspace_root=_resolved(workspace_root),
            conversation_id=str(raw.get("conversation_id") or ""),
            session_id=str(raw.get("session_id") or ""),
            title=str(raw.get("title") or "")[:200],
            request_summary=str(raw.get("request_summary") or "")[:4000],
            state=CodingTaskState(str(raw.get("state") or CodingTaskState.CREATED.value)),
            change_set_id=str(raw.get("change_set_id") or ""),
            change_set_ids=[
                str(value)
                for value in (raw.get("change_set_ids") or [])
                if isinstance(value, str) and value
            ][:32],
            plan_id=str(raw.get("plan_id") or ""),
            plan_revision=int(raw.get("plan_revision") or 0),
            error=str(raw.get("error") or "")[:500],
            recovery_status=str(raw.get("recovery_status") or "")[:60],
            last_operation=str(raw.get("last_operation") or "")[:60],
            created_at=float(raw.get("created_at") or 0.0),
            updated_at=float(raw.get("updated_at") or 0.0),
            transitions=[
                str(value)
                for value in (raw.get("transitions") or [])
                if isinstance(value, str)
            ][-50:],
        )
        return task

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "workspace_root": self.workspace_root,
            "conversation_id": self.conversation_id,
            "session_id": self.session_id,
            "title": self.title,
            "request_summary": self.request_summary,
            "state": self.state.value,
            "change_set_id": self.change_set_id,
            "change_set_ids": list(self.change_set_ids),
            "plan_id": self.plan_id,
            "plan_revision": self.plan_revision,
            "error": self.error,
            "recovery_status": self.recovery_status,
            "last_operation": self.last_operation,
            "transitions": list(self.transitions),
        }


class CodingTaskService:
    """Thread-safe, bounded registry of controlled coding-task lifecycles."""

    def __init__(
        self,
        *,
        max_tasks: int = 200,
        workflow_store: Any | None = None,
    ) -> None:
        self._max_tasks = max(10, int(max_tasks))
        self._tasks: dict[str, CodingTask] = {}
        self._lock = threading.RLock()
        self._workflow_store = workflow_store
        self.recovery_issues: list[str] = []
        self._load_persisted()

    def _load_persisted(self) -> None:
        store = self._workflow_store
        if store is None:
            return
        load_error = str(getattr(store, "workflow_load_error", "") or "")
        if load_error:
            self.recovery_issues.append(f"Coding task records could not be loaded: {load_error}")
            return
        try:
            section = store.get_workflow_section("coding_tasks")
        except Exception as exc:
            self.recovery_issues.append(f"Coding task records unavailable: {exc}")
            return
        if section is None:
            return
        items = section.get("tasks") if isinstance(section, dict) else None
        if not isinstance(items, list):
            self.recovery_issues.append("Coding task record section is malformed")
            return
        for index, raw in enumerate(items[: self._max_tasks]):
            try:
                task = CodingTask.from_persisted_dict(raw)
            except Exception as exc:
                self.recovery_issues.append(
                    f"Coding task record #{index + 1} rejected: {exc}"
                )
                continue
            self._tasks[task.task_id] = task

    def _persist_locked(self) -> None:
        store = self._workflow_store
        if store is None:
            return
        payload = {
            "version": 1,
            "tasks": [task.to_persisted_dict() for task in self._tasks.values()],
        }
        try:
            store.save_workflow_section("coding_tasks", payload)
        except Exception as exc:
            raise CodingTaskError(f"Coding task state could not be persisted: {exc}") from exc

    def flush(self) -> None:
        with self._lock:
            self._persist_locked()

    @staticmethod
    def _task_snapshot(task: CodingTask) -> dict[str, Any]:
        return task.to_persisted_dict()

    @staticmethod
    def _restore_task(task: CodingTask, snapshot: dict[str, Any]) -> None:
        restored = CodingTask.from_persisted_dict(snapshot)
        task.__dict__.update(restored.__dict__)

    def _commit_task_locked(self, task: CodingTask, snapshot: dict[str, Any]) -> None:
        try:
            self._persist_locked()
        except Exception:
            self._restore_task(task, snapshot)
            raise

    def create_task(
        self,
        *,
        task_id: str = "",
        workspace_root: str | Path,
        conversation_id: str = "",
        session_id: str = "",
        title: str = "",
        request_summary: str = "",
    ) -> CodingTask:
        root = _resolved(workspace_root)
        if not root:
            raise CodingTaskError("A coding task requires a workspace identity")
        with self._lock:
            if task_id and task_id in self._tasks:
                existing = self._tasks[task_id]
                if existing.workspace_root != root:
                    raise CodingTaskWorkspaceMismatch(
                        "Coding task belongs to a different workspace"
                    )
                return existing
            task = CodingTask(
                task_id=task_id or f"ct_{uuid.uuid4().hex[:12]}",
                workspace_root=root,
                conversation_id=str(conversation_id or ""),
                session_id=str(session_id or ""),
                title=str(title or "")[:200],
                request_summary=str(request_summary or "")[:4000],
            )
            task.touch(CodingTaskState.CREATED)
            self._tasks[task.task_id] = task
            try:
                self._persist_locked()
            except Exception:
                self._tasks.pop(task.task_id, None)
                raise
            self._prune_locked()
            return task

    def get(self, task_id: str) -> CodingTask | None:
        with self._lock:
            return self._tasks.get(str(task_id or ""))

    def get_by_change_set(self, change_set_id: str) -> CodingTask | None:
        if not change_set_id:
            return None
        with self._lock:
            for task in self._tasks.values():
                if task.change_set_id == change_set_id:
                    return task
        return None

    def list_tasks(self) -> list[CodingTask]:
        with self._lock:
            return sorted(self._tasks.values(), key=lambda t: t.created_at, reverse=True)

    def transition(
        self,
        task_id: str,
        new_state: CodingTaskState | str,
        *,
        workspace_root: str | Path | None = None,
        reason: str = "",
    ) -> CodingTask:
        target = CodingTaskState(new_state)
        with self._lock:
            task = self._require(task_id)
            if workspace_root is not None and _resolved(workspace_root) != task.workspace_root:
                raise CodingTaskWorkspaceMismatch(
                    "Coding task belongs to a different workspace"
                )
            if target is CodingTaskState.CANCELLED:
                if task.state is CodingTaskState.CANCELLED:
                    return task
                if task.state not in _TERMINAL_STATES:
                    snapshot = self._task_snapshot(task)
                    task.error = reason or task.error
                    task.touch(target)
                    self._commit_task_locked(task, snapshot)
                    return task
            if target not in _ALLOWED_TRANSITIONS.get(task.state, set()):
                raise InvalidCodingTaskTransition(
                    f"Cannot move coding task from {task.state.value} to {target.value}"
                )
            snapshot = self._task_snapshot(task)
            if reason:
                task.error = reason
            task.touch(target)
            self._commit_task_locked(task, snapshot)
            return task

    def link_session(
        self,
        task_id: str,
        session_id: str,
        *,
        workspace_root: str | Path | None = None,
    ) -> CodingTask:
        """Bind an attached ACP session identity to a durable coding task."""
        sid = str(session_id or "").strip()
        if not sid:
            raise CodingTaskError("An ACP session identity is required")
        with self._lock:
            task = self._require(task_id)
            if workspace_root is not None and _resolved(workspace_root) != task.workspace_root:
                raise CodingTaskWorkspaceMismatch(
                    "Coding task belongs to a different workspace"
                )
            if task.session_id == sid:
                return task
            snapshot = self._task_snapshot(task)
            task.session_id = sid
            task.updated_at = time.time()
            self._commit_task_locked(task, snapshot)
            return task

    def cancel(self, task_id: str, reason: str = "cancelled by user") -> CodingTask:
        return self.transition(task_id, CodingTaskState.CANCELLED, reason=reason)

    def fail(self, task_id: str, reason: str = "task failed") -> CodingTask:
        with self._lock:
            task = self._require(task_id)
            if task.state in _TERMINAL_STATES:
                return task
            snapshot = self._task_snapshot(task)
            task.error = reason
            task.touch(CodingTaskState.FAILED)
            self._commit_task_locked(task, snapshot)
            return task

    def invalidate_workspace_change(self, new_workspace_root: str | Path) -> int:
        """Cancel pending tasks belonging to a workspace that is no longer active."""
        new_root = _resolved(new_workspace_root)
        changed = 0
        with self._lock:
            for task in self._tasks.values():
                if task.state in _PENDING_STATES and task.workspace_root != new_root:
                    snapshot = self._task_snapshot(task)
                    task.error = "workspace changed while task was pending"
                    task.touch(CodingTaskState.CANCELLED)
                    self._commit_task_locked(task, snapshot)
                    changed += 1
        return changed

    def link_change_set(
        self,
        task_id: str,
        change_set_id: str,
        *,
        workspace_root: str | Path | None = None,
        change_set_workspace: str | Path | None = None,
    ) -> CodingTask:
        if not change_set_id:
            raise CodingTaskError("A change set identity is required")
        with self._lock:
            task = self._require(task_id)
            if workspace_root is not None and _resolved(workspace_root) != task.workspace_root:
                raise CodingTaskWorkspaceMismatch(
                    "Coding task belongs to a different workspace"
                )
            if change_set_workspace is not None:
                if _resolved(change_set_workspace) != task.workspace_root:
                    raise CodingTaskWorkspaceMismatch(
                        "Change set belongs to a different workspace"
                    )
            if task.change_set_id:
                if task.change_set_id == change_set_id:
                    return task
                raise DuplicateCodingTaskChangeSet(
                    "Coding task is already linked to another change set"
                )
            snapshot = self._task_snapshot(task)
            task.change_set_id = str(change_set_id)
            if task.change_set_id not in task.change_set_ids:
                task.change_set_ids.append(task.change_set_id)
            if task.state in {
                CodingTaskState.GENERATING_CHANGES,
                CodingTaskState.VALIDATING_PROPOSAL,
            }:
                task.touch(CodingTaskState.WAITING_FOR_REVIEW)
            elif task.state is CodingTaskState.WAITING_FOR_REVIEW:
                task.updated_at = time.time()
            self._commit_task_locked(task, snapshot)
            return task

    def link_additional_change_set(
        self,
        task_id: str,
        change_set_id: str,
        *,
        workspace_root: str | Path | None = None,
        change_set_workspace: str | Path | None = None,
    ) -> CodingTask:
        """Link a separate step proposal to the same task and accepted plan."""
        if not change_set_id:
            raise CodingTaskError("A change set identity is required")
        with self._lock:
            task = self._require(task_id)
            if workspace_root is not None and _resolved(workspace_root) != task.workspace_root:
                raise CodingTaskWorkspaceMismatch(
                    "Coding task belongs to a different workspace"
                )
            if change_set_workspace is not None:
                if _resolved(change_set_workspace) != task.workspace_root:
                    raise CodingTaskWorkspaceMismatch(
                        "Change set belongs to a different workspace"
                    )
            if change_set_id in task.change_set_ids:
                return task
            if not task.plan_id or not task.plan_revision:
                raise CodingTaskError(
                    "Additional step proposals require an accepted implementation plan"
                )
            if len(task.change_set_ids) >= 32:
                raise CodingTaskError("Coding task has reached the change set limit")
            snapshot = self._task_snapshot(task)
            task.change_set_ids.append(str(change_set_id))
            if not task.change_set_id:
                task.change_set_id = str(change_set_id)
            task.updated_at = time.time()
            self._commit_task_locked(task, snapshot)
            return task

    def link_plan(
        self,
        task_id: str,
        plan_id: str,
        revision: int,
        *,
        workspace_root: str | Path | None = None,
    ) -> CodingTask:
        if not plan_id:
            raise CodingTaskError("A plan identity is required")
        with self._lock:
            task = self._require(task_id)
            if workspace_root is not None and _resolved(workspace_root) != task.workspace_root:
                raise CodingTaskWorkspaceMismatch(
                    "Coding task belongs to a different workspace"
                )
            if task.plan_id and task.plan_id != plan_id:
                raise CodingTaskError("Coding task is already linked to another plan")
            if revision < max(0, task.plan_revision):
                raise CodingTaskError("Plan revision cannot move backwards")
            snapshot = self._task_snapshot(task)
            task.plan_id = str(plan_id)
            task.plan_revision = int(revision)
            task.updated_at = time.time()
            if task.state in {
                CodingTaskState.PLAN_GENERATING,
                CodingTaskState.PLAN_VALIDATING,
            }:
                task.touch(CodingTaskState.WAITING_FOR_PLAN_REVIEW)
            self._commit_task_locked(task, snapshot)
            return task

    def sync_from_plan(self, plan: Any) -> CodingTask | None:
        plan_id = str(getattr(plan, "plan_id", "") or "")
        if not plan_id:
            return None
        revision = int(getattr(plan, "revision", 0) or 0)
        decision = str(
            getattr(
                getattr(plan, "user_decision", ""),
                "value",
                getattr(plan, "user_decision", ""),
            )
        )
        target = {
            "pending": CodingTaskState.WAITING_FOR_PLAN_REVIEW,
            "accepted": CodingTaskState.PLAN_ACCEPTED,
            "rejected": CodingTaskState.PLAN_REJECTED,
            "revision_requested": CodingTaskState.PLAN_REVISION_REQUESTED,
        }.get(decision)
        with self._lock:
            task = next(
                (t for t in self._tasks.values() if t.plan_id == plan_id), None
            )
            if task is None:
                return None
            if _resolved(getattr(plan, "workspace_root", "")) != task.workspace_root:
                raise CodingTaskWorkspaceMismatch(
                    "Plan belongs to a different workspace"
                )
            if task.plan_revision != revision:
                if task.plan_revision > revision:
                    return task
                task.plan_revision = revision
            if target is None:
                return task
            if task.state is target:
                return task
            if target is CodingTaskState.WAITING_FOR_PLAN_REVIEW and task.state in {
                CodingTaskState.PLAN_GENERATING,
                CodingTaskState.PLAN_VALIDATING,
            }:
                task.touch(target)
            elif target in {
                CodingTaskState.PLAN_ACCEPTED,
                CodingTaskState.PLAN_REJECTED,
                CodingTaskState.PLAN_REVISION_REQUESTED,
            } and target in _ALLOWED_TRANSITIONS.get(task.state, set()):
                task.touch(target)
            elif target is CodingTaskState.PLAN_GENERATING and task.state is CodingTaskState.PLAN_REVISION_REQUESTED:
                task.touch(target)
            self._persist_locked()
            return task

    def sync_from_change_set(self, change_set: Any) -> CodingTask | None:
        """Reflect the existing ChangeSetService state onto the linked task."""
        change_set_id = str(getattr(change_set, "change_set_id", "") or "")
        if not change_set_id:
            return None
        change_set_workspace = _resolved(getattr(change_set, "workspace_root", "") or "")
        state_value = str(getattr(getattr(change_set, "state", ""), "value", getattr(change_set, "state", "")))
        target = {
            "ready_for_review": CodingTaskState.WAITING_FOR_REVIEW,
            "reviewed": CodingTaskState.WAITING_FOR_APPROVAL,
            "approved": CodingTaskState.WAITING_FOR_APPROVAL,
            "applied": CodingTaskState.VERIFYING,
            "verified": CodingTaskState.COMPLETED,
            "rolled_back": CodingTaskState.COMPLETED,
            "rejected": CodingTaskState.REJECTED,
            "expired": CodingTaskState.FAILED,
            "invalidated": CodingTaskState.FAILED,
            "failed": CodingTaskState.FAILED,
            "partial_failure": CodingTaskState.RECOVERY_REQUIRED,
            "manual_recovery_required": CodingTaskState.RECOVERY_REQUIRED,
        }.get(state_value)
        if target is None:
            return None
        with self._lock:
            task = self.get_by_change_set(change_set_id)
            if task is None:
                return None
            if change_set_workspace and change_set_workspace != task.workspace_root:
                raise CodingTaskWorkspaceMismatch(
                    "Change set belongs to a different workspace"
                )
            if task.state in _TERMINAL_STATES or task.state is target:
                return task
            if target is CodingTaskState.VERIFYING and task.state in {
                CodingTaskState.WAITING_FOR_REVIEW,
                CodingTaskState.WAITING_FOR_APPROVAL,
            }:
                task.touch(CodingTaskState.APPLYING)
            if target not in _ALLOWED_TRANSITIONS.get(task.state, set()):
                return task
            task.touch(target)
            if target in {
                CodingTaskState.APPLYING,
                CodingTaskState.VERIFYING,
                CodingTaskState.COMPLETED,
                CodingTaskState.FAILED,
                CodingTaskState.RECOVERY_REQUIRED,
            }:
                task.error = ""
            self._persist_locked()
            return task

    def _require(self, task_id: str) -> CodingTask:
        task = self._tasks.get(str(task_id or ""))
        if task is None:
            raise CodingTaskError(f"Unknown coding task: {task_id}")
        return task

    def _prune_locked(self) -> None:
        if len(self._tasks) <= self._max_tasks:
            return
        finished = sorted(
            (t for t in self._tasks.values() if t.state in _TERMINAL_STATES),
            key=lambda t: t.updated_at,
        )
        for task in finished[: len(self._tasks) - self._max_tasks]:
            self._tasks.pop(task.task_id, None)
