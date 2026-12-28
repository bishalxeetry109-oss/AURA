"""Single authority for coding-agent activity and direct-model helper requests.

Kilo ACP remains the autonomous coding agent. Direct Ollama calls (commit
messages, inline edits, titles, ghost text) are coordinated here so they:

* never duplicate an identical in-flight inference;
* never overwrite files an active agent task is editing;
* are bounded by a timeout and can be cancelled;
* release every lock and lease when a task finishes.

The coordinator is Qt-free and thread-safe so services and workers can use it
from any thread.
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

WRITE_ROLES = {"inline_edit", "edit", "rewrite", "apply"}
READ_ONLY_ROLES = {"commit_message", "title", "explain", "ghost_text", "summary"}
DEFAULT_HELPER_TTL_SECONDS = 300.0

_FILE_KEYS = ("path", "file_path", "filePath", "abs_path", "absolute_path", "target_file", "filename")
_FILE_LIST_KEYS = ("paths", "files", "file_paths", "changed_files")


class CoordinatorError(RuntimeError):
    """Base error for coordination conflicts."""


class FileLockConflict(CoordinatorError):
    """The requested file is currently owned by another agent/helper."""

    def __init__(self, path: str, owner: str) -> None:
        self.path = path
        self.owner = owner
        super().__init__(f"File is locked by {owner or 'another task'}: {path}")


class HelperUnavailable(CoordinatorError):
    """A helper request could not be admitted (agent busy / timeout)."""


class DuplicateInferenceError(CoordinatorError):
    """An identical helper request is already in flight."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"Duplicate inference already in flight: {key}")


@dataclass
class AgentTask:
    task_id: str
    session_id: str = ""
    cwd: str = ""
    state: str = "running"
    model: str = ""
    started_at: float = field(default_factory=time.monotonic)
    finished_at: float | None = None
    files: set[str] = field(default_factory=set)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "session_id": self.session_id,
            "cwd": self.cwd,
            "state": self.state,
            "model": self.model,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "files": sorted(self.files),
        }


@dataclass
class HelperLease:
    token: str
    role: str
    key: str
    target_files: tuple[str, ...]
    created_at: float
    expires_at: float
    model: str = ""
    cancelled: threading.Event = field(default_factory=threading.Event)

    @property
    def expired(self) -> bool:
        return time.monotonic() >= self.expires_at

    def cancel(self) -> None:
        self.cancelled.set()

    def to_dict(self) -> dict[str, Any]:
        return {
            "token": self.token,
            "role": self.role,
            "key": self.key,
            "target_files": list(self.target_files),
            "model": self.model,
            "expires_at": self.expires_at,
            "cancelled": self.cancelled.is_set(),
        }


def normalize_path(path: str | os.PathLike[str], cwd: str | os.PathLike[str] | None = None) -> str:
    raw = os.fspath(path or "")
    if not raw:
        return ""
    if cwd and not os.path.isabs(raw):
        raw = os.path.join(os.fspath(cwd), raw)
    return os.path.normcase(os.path.normpath(os.path.abspath(raw)))


class ArbitrationOutcome(StrEnum):
    GRANTED = "granted"
    QUEUED = "queued"
    WAITING_FOR_LOCK = "waiting_for_lock"
    CONFLICT = "conflict"
    DENIED = "denied"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    OWNER_INVALID = "owner_invalid"
    RECOVERY_REQUIRED = "recovery_required"


@dataclass
class WorkspaceLease:
    workspace_root: str
    task_id: str
    session_id: str = ""
    operation: str = "coding_task"
    paths: list[str] = field(default_factory=list)
    state: str = "granted"
    created_at: float = 0.0
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "workspace_root": self.workspace_root,
            "task_id": self.task_id,
            "session_id": self.session_id,
            "operation": self.operation,
            "paths": list(self.paths),
            "state": self.state,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class ArbitrationRequest:
    request_id: str
    task_id: str
    workspace_root: str
    paths: list[str]
    operation: str
    state: ArbitrationOutcome
    reason: str = ""
    created_at: float = 0.0
    updated_at: float = 0.0
    expires_at: float = 0.0
    sequence: int = 0
    session_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "task_id": self.task_id,
            "workspace_root": self.workspace_root,
            "paths": list(self.paths),
            "operation": self.operation,
            "state": self.state.value,
            "reason": self.reason,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "expires_at": self.expires_at,
            "sequence": self.sequence,
            "session_id": self.session_id,
        }


@dataclass
class ArbitrationResult:
    outcome: ArbitrationOutcome
    reason: str = ""
    request_id: str = ""
    lease: WorkspaceLease | None = None
    conflicts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome.value,
            "reason": self.reason,
            "request_id": self.request_id,
            "lease": self.lease.to_dict() if self.lease else None,
            "conflicts": list(self.conflicts),
        }


@dataclass
class CoordinationEvent:
    event_id: str
    timestamp: float
    workspace_id: str
    task_id: str
    session_registration_id: str
    execution_generation: int
    category: str
    outcome: str
    reason: str
    persisted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "workspace_id": self.workspace_id,
            "task_id": self.task_id,
            "session_registration_id": self.session_registration_id,
            "execution_generation": self.execution_generation,
            "category": self.category,
            "outcome": self.outcome,
            "reason": self.reason[:200],
            "persisted": self.persisted,
        }


class AgentCoordinator:
    def __init__(
        self,
        *,
        helper_ttl_seconds: float = DEFAULT_HELPER_TTL_SECONDS,
        max_queue_size: int = 64,
        max_active_tasks: int = 8,
        queue_timeout_seconds: float = 300.0,
        workflow_store: Any | None = None,
        clock: Any | None = None,
    ) -> None:
        self._cond = threading.Condition(threading.RLock())
        self._tasks: dict[str, AgentTask] = {}
        self._locks: dict[str, dict[str, int]] = {}
        self._helpers: dict[str, HelperLease] = {}
        self._inflight: dict[str, str] = {}
        self._helper_ttl = max(1.0, float(helper_ttl_seconds))
        self._cancelled_tokens: set[str] = set()
        self._workspace_leases: dict[str, WorkspaceLease] = {}
        self._queue: list[ArbitrationRequest] = []
        self._queue_history: list[ArbitrationRequest] = []
        self._queue_seq = 0
        self._max_queue_size = max(1, int(max_queue_size))
        self._max_active_tasks = max(1, int(max_active_tasks))
        self._queue_timeout = max(1.0, float(queue_timeout_seconds))
        self._workflow_store = workflow_store
        self._clock = clock or time.time
        self._events: list[CoordinationEvent] = []
        self._seen_event_ids: set[str] = set()
        self._max_events = 500
        self.last_telemetry_error = ""
        self.recovery_issues: list[str] = []
        self._resource_monitor: Any | None = None
        self._load_events()

    # -- workspace arbitration and bounded queue ----------------------
    def configure_resource_monitor(self, monitor: Any | None) -> None:
        with self._cond:
            self._resource_monitor = monitor

    def resource_warnings(self) -> list[str]:
        monitor = self._resource_monitor
        if monitor is None:
            return []
        try:
            value = monitor() if callable(monitor) else monitor
        except Exception:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, (list, tuple, set)):
            return [str(item) for item in value if str(item)]
        return []

    def configure_workflow_store(self, store: Any | None) -> None:
        with self._cond:
            self._workflow_store = store
            self._load_events()

    def _load_events(self) -> None:
        store = self._workflow_store
        if store is None:
            return
        try:
            section = store.get_workflow_section("coordination_events")
        except Exception as exc:
            self.recovery_issues.append(f"Coordination telemetry unavailable: {exc}")
            return
        if section is None:
            return
        raw_events = section.get("events") if isinstance(section, dict) else None
        if not isinstance(raw_events, list):
            self.recovery_issues.append("Coordination telemetry section is malformed")
            return
        for raw in raw_events[-self._max_events:]:
            if not isinstance(raw, dict):
                self.recovery_issues.append("Malformed coordination telemetry record ignored")
                continue
            event_id = str(raw.get("event_id") or "")
            if not event_id:
                self.recovery_issues.append("Coordination telemetry record lacks an event id")
                continue
            try:
                event = CoordinationEvent(
                    event_id=event_id,
                    timestamp=float(raw.get("timestamp") or 0.0),
                    workspace_id=str(raw.get("workspace_id") or ""),
                    task_id=str(raw.get("task_id") or ""),
                    session_registration_id=str(
                        raw.get("session_registration_id") or ""
                    ),
                    execution_generation=int(raw.get("execution_generation") or 0),
                    category=str(raw.get("category") or ""),
                    outcome=str(raw.get("outcome") or ""),
                    reason=str(raw.get("reason") or ""),
                    persisted=bool(raw.get("persisted")),
                )
            except Exception:
                self.recovery_issues.append("Malformed coordination telemetry record ignored")
                continue
            self._events.append(event)
            self._seen_event_ids.add(event.event_id)
        if len(self._events) > self._max_events:
            removed = self._events[: len(self._events) - self._max_events]
            self._events = self._events[-self._max_events:]
            for event in removed:
                self._seen_event_ids.discard(event.event_id)

    def _persist_events_locked(self) -> None:
        store = self._workflow_store
        if store is None:
            return
        try:
            store.save_workflow_section(
                "coordination_events",
                {
                    "version": 1,
                    "events": [event.to_dict() for event in self._events[-self._max_events:]],
                },
            )
            self.last_telemetry_error = ""
        except Exception as exc:
            self.last_telemetry_error = str(exc)

    def record_coordination_event(
        self,
        *,
        workspace_id: str = "",
        task_id: str = "",
        session_registration_id: str = "",
        execution_generation: int = 0,
        category: str,
        outcome: str,
        reason: str = "",
        event_id: str = "",
    ) -> CoordinationEvent:
        with self._cond:
            if event_id and event_id in self._seen_event_ids:
                return next(
                    event for event in reversed(self._events) if event.event_id == event_id
                )
            now = float(self._clock())
            event = CoordinationEvent(
                event_id=str(event_id or f"coord_{uuid.uuid4().hex[:12]}"),
                timestamp=now,
                workspace_id=str(workspace_id or ""),
                task_id=str(task_id or ""),
                session_registration_id=str(session_registration_id or ""),
                execution_generation=max(0, int(execution_generation or 0)),
                category=str(category or "coordination")[:80],
                outcome=str(outcome or "")[:80],
                reason=str(reason or "")[:200],
                persisted=False,
            )
            self._events.append(event)
            self._seen_event_ids.add(event.event_id)
            if len(self._events) > self._max_events:
                removed = self._events[: len(self._events) - self._max_events]
                self._events = self._events[-self._max_events:]
                for item in removed:
                    self._seen_event_ids.discard(item.event_id)
            if self._workflow_store is None:
                event.persisted = False
                return event
            try:
                self._persist_events_locked()
            except Exception as exc:
                self.last_telemetry_error = str(exc)
            if self.last_telemetry_error:
                event.persisted = False
            else:
                event.persisted = True
            return event

    def coordination_events(self, limit: int = 100) -> list[CoordinationEvent]:
        with self._cond:
            return list(self._events[-max(1, int(limit)):])

    def _workspace_conflict_locked(
        self, task_id: str, workspace_root: str, paths: list[str], session_id: str = ""
    ) -> tuple[list[str], bool]:
        conflicts: list[str] = []
        lease = self._workspace_leases.get(workspace_root)
        if lease is not None and lease.task_id != task_id:
            conflicts.append(f"workspace owned by {lease.task_id}")
        for path in paths:
            owners = self._locks.get(path)
            if owners and any(owner != task_id for owner in owners):
                conflicts.append(
                    f"path locked by {', '.join(sorted(o for o in owners if o != task_id))}"
                )
        for task in self._tasks.values():
            if task.task_id == task_id:
                continue
            if normalize_path(task.cwd or "") == workspace_root and task.state in {
                "running",
                "cancelling",
                "applying",
                "rolling_back",
            }:
                conflicts.append(f"active task {task.task_id} owns workspace")
        existing_task = self._tasks.get(task_id)
        if (
            session_id
            and existing_task is not None
            and existing_task.session_id
            and existing_task.session_id != session_id
        ):
            return conflicts, True
        if len(self._tasks) >= self._max_active_tasks and task_id not in self._tasks:
            conflicts.append("worker capacity limit reached")
        return conflicts, False

    def _queue_request_locked(
        self,
        task_id: str,
        workspace_root: str,
        paths: list[str],
        operation: str,
        reason: str,
        session_id: str = "",
    ) -> ArbitrationResult:
        for existing in self._queue:
            if existing.task_id == task_id and existing.state in {
                ArbitrationOutcome.QUEUED,
                ArbitrationOutcome.WAITING_FOR_LOCK,
            }:
                existing.workspace_root = workspace_root
                existing.paths = list(paths)
                existing.reason = reason
                existing.updated_at = float(self._clock())
                return ArbitrationResult(existing.state, reason, existing.request_id)
        if len(self._queue) >= self._max_queue_size:
            self.record_coordination_event(
                task_id=task_id,
                workspace_id=workspace_root,
                category="arbitration",
                outcome="conflict",
                reason="queue capacity limit reached",
            )
            return ArbitrationResult(
                ArbitrationOutcome.CONFLICT, "queue capacity limit reached"
            )
        self._queue_seq += 1
        now = float(self._clock())
        request = ArbitrationRequest(
            request_id=f"arb_{uuid.uuid4().hex[:12]}",
            task_id=task_id,
            workspace_root=workspace_root,
            paths=list(paths),
            operation=str(operation or "coding_task"),
            state=(
                ArbitrationOutcome.WAITING_FOR_LOCK
                if any("path locked" in item for item in [reason])
                else ArbitrationOutcome.QUEUED
            ),
            reason=reason,
            created_at=now,
            updated_at=now,
            expires_at=now + self._queue_timeout,
            sequence=self._queue_seq,
            session_id=str(session_id or ""),
        )
        self._queue.append(request)
        self.record_coordination_event(
            task_id=task_id,
            workspace_id=workspace_root,
            category="queue",
            outcome=request.state.value,
            reason=reason,
        )
        return ArbitrationResult(request.state, reason, request.request_id)

    def acquire_workspace(
        self,
        task_id: str,
        workspace_root: str,
        *,
        paths: list[str] | tuple[str, ...] = (),
        operation: str = "coding_task",
        session_id: str = "",
        actor: str = "kali",
        allow_queue: bool = True,
    ) -> ArbitrationResult:
        if str(actor) == "model":
            self.record_coordination_event(
                task_id=task_id,
                workspace_id=workspace_root,
                category="arbitration",
                outcome="denied",
                reason="model actor may not own workspace arbitration",
            )
            return ArbitrationResult(
                ArbitrationOutcome.DENIED,
                "model actor may not own workspace arbitration",
            )
        try:
            root = normalize_path(workspace_root)
        except Exception as exc:
            return ArbitrationResult(ArbitrationOutcome.DENIED, str(exc))
        if not task_id or not root:
            return ArbitrationResult(
                ArbitrationOutcome.OWNER_INVALID,
                "task and workspace identity are required",
            )
        normalized_paths = [normalize_path(path, root) for path in paths if path]
        with self._cond:
            conflicts, owner_invalid = self._workspace_conflict_locked(
                task_id, root, normalized_paths, session_id
            )
            if owner_invalid:
                self.record_coordination_event(
                    task_id=task_id,
                    workspace_id=root,
                    category="arbitration",
                    outcome="owner_invalid",
                    reason="session ownership mismatch",
                )
                return ArbitrationResult(
                    ArbitrationOutcome.OWNER_INVALID,
                    "task cannot take ownership of another task's session",
                )
            if conflicts:
                reason = "; ".join(dict.fromkeys(conflicts))
                if allow_queue and "worker capacity limit" not in reason:
                    return self._queue_request_locked(
                        task_id,
                        root,
                        normalized_paths,
                        operation,
                        reason,
                        session_id=session_id,
                    )
                self.record_coordination_event(
                    task_id=task_id,
                    workspace_id=root,
                    category="arbitration",
                    outcome="conflict",
                    reason=reason,
                )
                return ArbitrationResult(
                    ArbitrationOutcome.CONFLICT, reason, conflicts=conflicts
                )
            try:
                self._lock_files_locked(task_id, normalized_paths)
            except FileLockConflict as exc:
                if allow_queue:
                    return self._queue_request_locked(
                        task_id,
                        root,
                        normalized_paths,
                        operation,
                        str(exc),
                        session_id=session_id,
                    )
                return ArbitrationResult(
                    ArbitrationOutcome.CONFLICT, str(exc), conflicts=[exc.path]
                )
            existing_task = self._tasks.get(task_id)
            if existing_task is None:
                existing_task = AgentTask(
                    task_id=task_id,
                    session_id=str(session_id or ""),
                    cwd=root,
                    state="running",
                )
                self._tasks[task_id] = existing_task
            else:
                existing_task.cwd = root
                existing_task.state = "running"
                if session_id:
                    existing_task.session_id = str(session_id)
            now = float(self._clock())
            lease = WorkspaceLease(
                workspace_root=root,
                task_id=task_id,
                session_id=str(session_id or ""),
                operation=str(operation or "coding_task"),
                paths=normalized_paths,
                state="granted",
                created_at=now,
                updated_at=now,
            )
            self._workspace_leases[root] = lease
            for warning in self.resource_warnings():
                self.record_coordination_event(
                    task_id=task_id,
                    workspace_id=root,
                    category="resource",
                    outcome="warning",
                    reason=warning,
                )
            self.record_coordination_event(
                task_id=task_id,
                workspace_id=root,
                category="arbitration",
                outcome="granted",
                reason=operation,
            )
            self._cond.notify_all()
            return ArbitrationResult(
                ArbitrationOutcome.GRANTED,
                request_id="",
                lease=lease,
            )

    def release_arbitration(
        self, task_id: str, *, state: str = "released", reason: str = ""
    ) -> bool:
        released_any = False
        with self._cond:
            for root in list(self._workspace_leases):
                lease = self._workspace_leases.get(root)
                if lease is not None and lease.task_id == task_id:
                    lease.state = state
                    lease.updated_at = float(self._clock())
                    self._workspace_leases.pop(root, None)
                    released_any = True
            unlocked = self._unlock_owner_locked(task_id)
            if unlocked:
                released_any = True
            task = self._tasks.pop(task_id, None)
            if task is not None:
                task.state = state
                task.finished_at = time.monotonic()
                task.files.clear()
                released_any = True
            for request in self._queue:
                if (
                    request.task_id == task_id
                    and request.state
                    in {ArbitrationOutcome.QUEUED, ArbitrationOutcome.WAITING_FOR_LOCK}
                ):
                    request.state = (
                        ArbitrationOutcome.CANCELLED
                        if state == "cancelled"
                        else ArbitrationOutcome.EXPIRED
                    )
                    request.reason = reason or state
                    request.updated_at = float(self._clock())
            if released_any:
                self.record_coordination_event(
                    task_id=task_id,
                    category="lock" if unlocked else "arbitration",
                    outcome=state,
                    reason=reason,
                )
            self._cond.notify_all()
        return released_any

    def cancel_queued_task(self, task_id: str, *, reason: str = "cancelled by user") -> bool:
        changed = False
        with self._cond:
            for request in self._queue:
                if (
                    request.task_id == task_id
                    and request.state
                    in {ArbitrationOutcome.QUEUED, ArbitrationOutcome.WAITING_FOR_LOCK}
                ):
                    request.state = ArbitrationOutcome.CANCELLED
                    request.reason = reason
                    request.updated_at = float(self._clock())
                    changed = True
            self.record_coordination_event(
                task_id=task_id, category="queue", outcome="cancelled", reason=reason
            )
            self._cond.notify_all()
        return changed

    def process_arbitration_queue(self) -> list[ArbitrationResult]:
        results: list[ArbitrationResult] = []
        now = float(self._clock())
        with self._cond:
            remaining: list[ArbitrationRequest] = []
            for request in sorted(self._queue, key=lambda item: (item.sequence, item.created_at)):
                if request.state not in {
                    ArbitrationOutcome.QUEUED,
                    ArbitrationOutcome.WAITING_FOR_LOCK,
                }:
                    self._queue_history.append(request)
                    continue
                if now > request.expires_at:
                    request.state = ArbitrationOutcome.EXPIRED
                    request.reason = "queue wait expired"
                    request.updated_at = now
                    self._queue_history.append(request)
                    results.append(
                        ArbitrationResult(
                            ArbitrationOutcome.EXPIRED,
                            request.reason,
                            request.request_id,
                        )
                    )
                    continue
                conflicts, owner_invalid = self._workspace_conflict_locked(
                    request.task_id,
                    request.workspace_root,
                    request.paths,
                    request.session_id,
                )
                if owner_invalid or conflicts:
                    remaining.append(request)
                    continue
                try:
                    self._lock_files_locked(request.task_id, request.paths)
                except FileLockConflict:
                    remaining.append(request)
                    continue
                task = self._tasks.get(request.task_id)
                if task is None:
                    task = AgentTask(
                        task_id=request.task_id,
                        session_id=request.session_id,
                        cwd=request.workspace_root,
                        state="running",
                    )
                    self._tasks[request.task_id] = task
                else:
                    task.cwd = request.workspace_root
                    task.state = "running"
                lease = WorkspaceLease(
                    workspace_root=request.workspace_root,
                    task_id=request.task_id,
                    session_id=request.session_id,
                    operation=request.operation,
                    paths=list(request.paths),
                    state="granted",
                    created_at=now,
                    updated_at=now,
                )
                self._workspace_leases[request.workspace_root] = lease
                request.state = ArbitrationOutcome.GRANTED
                request.updated_at = now
                self._queue_history.append(request)
                self.record_coordination_event(
                    task_id=request.task_id,
                    workspace_id=request.workspace_root,
                    category="queue",
                    outcome="granted",
                    reason="lock released; queued task advanced",
                )
                results.append(
                    ArbitrationResult(
                        ArbitrationOutcome.GRANTED,
                        "queue advanced",
                        request.request_id,
                        lease=lease,
                    )
                )
            self._queue = remaining
            if len(self._queue_history) > self._max_queue_size * 4:
                self._queue_history = self._queue_history[-self._max_queue_size * 4:]
        return results

    def queue_entries(self) -> list[ArbitrationRequest]:
        with self._cond:
            return list(self._queue)

    def workspace_leases(self) -> list[WorkspaceLease]:
        with self._cond:
            return list(self._workspace_leases.values())

    def orphaned_locks(self) -> dict[str, list[str]]:
        with self._cond:
            valid_owners = set(self._tasks) | {
                f"helper:{token}" for token in self._helpers
            }
            return {
                path: sorted(owner for owner in owners if owner not in valid_owners)
                for path, owners in self._locks.items()
                if any(owner not in valid_owners for owner in owners)
            }

    def release_orphaned_locks(self) -> list[str]:
        released: list[str] = []
        with self._cond:
            valid_owners = set(self._tasks) | {
                f"helper:{token}" for token in self._helpers
            }
            for path in list(self._locks):
                owners = self._locks.get(path) or {}
                for owner in list(owners):
                    if owner not in valid_owners:
                        owners.pop(owner, None)
                        released.append(path)
                if not owners:
                    self._locks.pop(path, None)
            if released:
                self.record_coordination_event(
                    category="lock",
                    outcome="released_orphaned",
                    reason="released locks without active task or helper owners",
                )
            return released

    def coordination_snapshot(self) -> dict[str, Any]:
        with self._cond:
            return {
                "active_tasks": [task.to_dict() for task in self._tasks.values()],
                "workspace_leases": [
                    lease.to_dict() for lease in self._workspace_leases.values()
                ],
                "file_locks": {
                    path: sorted(owners) for path, owners in self._locks.items()
                },
                "orphaned_locks": self.orphaned_locks(),
                "queue": [request.to_dict() for request in self._queue],
                "queue_history": [
                    request.to_dict() for request in self._queue_history[-64:]
                ],
                "events": [event.to_dict() for event in self._events[-100:]],
                "max_queue_size": self._max_queue_size,
                "max_active_tasks": self._max_active_tasks,
                "last_telemetry_error": self.last_telemetry_error,
                "resource_warnings": self.resource_warnings(),
            }

    def invalidate_workspace_switch(self, new_workspace_root: str) -> int:
        """Release old-workspace reservations and cancel affected queued tasks."""
        try:
            new_root = normalize_path(new_workspace_root)
        except Exception:
            new_root = str(new_workspace_root or "")
        changed = 0
        with self._cond:
            for task_id, task in list(self._tasks.items()):
                task_root = normalize_path(task.cwd or "")
                if task_root and new_root and task_root != new_root:
                    self.release_arbitration(
                        task_id,
                        state="cancelled",
                        reason="workspace changed while task was active",
                    )
                    changed += 1
            for request in self._queue:
                if (
                    request.state
                    in {ArbitrationOutcome.QUEUED, ArbitrationOutcome.WAITING_FOR_LOCK}
                    and new_root
                    and request.workspace_root != new_root
                ):
                    request.state = ArbitrationOutcome.CANCELLED
                    request.reason = "workspace changed while task was queued"
                    request.updated_at = float(self._clock())
                    changed += 1
                elif request.state in {
                    ArbitrationOutcome.QUEUED,
                    ArbitrationOutcome.WAITING_FOR_LOCK,
                }:
                    remaining_root = normalize_path(request.workspace_root)
                    if new_root and remaining_root != new_root:
                        request.state = ArbitrationOutcome.CANCELLED
                        request.reason = "workspace changed while task was queued"
                        request.updated_at = float(self._clock())
                        changed += 1
            if changed:
                self.record_coordination_event(
                    category="arbitration",
                    outcome="cancelled",
                    reason="workspace switch invalidated old reservations",
                )
            self._cond.notify_all()
        return changed

    def cancel_active_task(self, task_id: str, *, reason: str = "cancelled by user") -> bool:
        with self._cond:
            task = self._tasks.get(task_id)
            if task is None:
                return False
            task.state = "cancelling"
            self.record_coordination_event(
                task_id=task_id,
                workspace_id=task.cwd,
                category="task",
                outcome="cancelling",
                reason=reason,
            )
            return True

    def retry_arbitration(self, task_id: str) -> ArbitrationResult:
        with self._cond:
            for request in self._queue:
                if request.task_id == task_id and request.state in {
                    ArbitrationOutcome.QUEUED,
                    ArbitrationOutcome.WAITING_FOR_LOCK,
                }:
                    request.expires_at = float(self._clock()) + self._queue_timeout
                    break
        results = self.process_arbitration_queue()
        for result in results:
            if result.lease is not None and result.lease.task_id == task_id:
                return result
        with self._cond:
            for request in self._queue:
                if request.task_id == task_id:
                    return ArbitrationResult(
                        request.state, request.reason, request.request_id
                    )
        return ArbitrationResult(
            ArbitrationOutcome.CONFLICT, "no matching arbitration request"
        )


    # -- agent tasks ---------------------------------------------------
    def register_task(
        self,
        task_id: str,
        *,
        session_id: str = "",
        cwd: str = "",
        files: list[str] | tuple[str, ...] | set[str] = (),
        model: str = "",
    ) -> AgentTask:
        if not task_id:
            task_id = uuid.uuid4().hex[:12]
        with self._cond:
            existing = self._tasks.get(task_id)
            if existing is not None:
                existing.state = "running"
                if session_id:
                    existing.session_id = session_id
                if cwd:
                    existing.cwd = cwd
                if model:
                    existing.model = model
                self._lock_files_locked(task_id, [normalize_path(f, cwd) for f in files])
                self._cond.notify_all()
                return existing
            task = AgentTask(task_id=task_id, session_id=session_id, cwd=cwd, model=model)
            self._tasks[task_id] = task
            self._lock_files_locked(task_id, [normalize_path(f, cwd) for f in files])
            self._cond.notify_all()
            return task

    def unregister_task(self, task_id: str, *, state: str = "completed") -> list[str]:
        with self._cond:
            task = self._tasks.pop(task_id, None)
            released = self._unlock_owner_locked(task_id)
            if task is not None:
                task.state = state
                task.finished_at = time.monotonic()
                task.files.clear()
            self._cond.notify_all()
            return released

    def set_task_state(self, task_id: str, state: str) -> bool:
        with self._cond:
            task = self._tasks.get(task_id)
            if task is None:
                return False
            task.state = state
            return True

    def active_tasks(self) -> list[AgentTask]:
        with self._cond:
            return list(self._tasks.values())

    def active_models(self) -> set[str]:
        """Models referenced by active agent tasks or helper leases."""
        with self._cond:
            models = {task.model for task in self._tasks.values() if task.model}
            models.update(lease.model for lease in self._helpers.values() if lease.model)
            return models

    def get_task(self, task_id: str) -> AgentTask | None:
        with self._cond:
            return self._tasks.get(task_id)

    def has_active_kilo_task(self) -> bool:
        with self._cond:
            return bool(self._tasks)

    # -- file locks ----------------------------------------------------
    def lock_files(self, owner: str, paths: list[str] | tuple[str, ...], *, cwd: str = "") -> list[str]:
        normalized = [normalize_path(p, cwd) for p in paths if normalize_path(p, cwd)]
        with self._cond:
            return self._lock_files_locked(owner, normalized)

    def _lock_files_locked(self, owner: str, paths: list[str]) -> list[str]:
        locked: list[str] = []
        task = self._tasks.get(owner)
        for path in paths:
            if not path:
                continue
            owners = self._locks.setdefault(path, {})
            for other in owners:
                if other != owner:
                    raise FileLockConflict(path, other)
            owners[owner] = owners.get(owner, 0) + 1
            if task is not None:
                task.files.add(path)
            locked.append(path)
        return locked

    def unlock_files(self, owner: str, paths: list[str] | tuple[str, ...] | None = None, *, cwd: str = "") -> int:
        with self._cond:
            if paths is None:
                return len(self._unlock_owner_locked(owner))
            released = 0
            for raw in paths:
                path = normalize_path(raw, cwd)
                owners = self._locks.get(path)
                if not owners or owner not in owners:
                    continue
                count = owners[owner] - 1
                if count <= 0:
                    owners.pop(owner, None)
                else:
                    owners[owner] = count
                if not owners:
                    self._locks.pop(path, None)
                released += 1
            self._cond.notify_all()
            return released

    def _unlock_owner_locked(self, owner: str) -> list[str]:
        released: list[str] = []
        for path in list(self._locks):
            owners = self._locks.get(path)
            if owners and owner in owners:
                owners.pop(owner, None)
                if not owners:
                    self._locks.pop(path, None)
                released.append(path)
        return released

    def lock_owner(self, path: str, *, cwd: str = "") -> str | None:
        key = normalize_path(path, cwd)
        with self._cond:
            owners = self._locks.get(key)
            if not owners:
                return None
            return next(iter(owners))

    def is_locked(self, path: str, *, cwd: str = "") -> bool:
        return self.lock_owner(path, cwd=cwd) is not None

    def locked_paths(self) -> dict[str, list[str]]:
        with self._cond:
            return {path: sorted(owners) for path, owners in self._locks.items()}

    def assert_writable(self, path: str, *, cwd: str = "") -> None:
        owner = self.lock_owner(path, cwd=cwd)
        if owner is not None:
            raise FileLockConflict(normalize_path(path, cwd), owner)
        with self._cond:
            if self._tasks and not path:
                raise HelperUnavailable("An agent task is active")

    def note_acp_event(self, task_id: str, event: Any) -> list[str]:
        """Lock files referenced by a Kilo ACP tool-call event."""
        paths = extract_event_paths(event)
        if not paths:
            return []
        with self._cond:
            cwd = self._tasks.get(task_id).cwd if task_id in self._tasks else ""
            locked: list[str] = []
            for raw in paths:
                path = normalize_path(raw, cwd)
                owners = self._locks.get(path)
                if owners and any(other != task_id for other in owners):
                    continue
                self._lock_files_locked(task_id, [path])
                locked.append(path)
            return locked

    # -- helper leases -------------------------------------------------
    def acquire_helper(
        self,
        role: str,
        *,
        key: str = "",
        target_files: list[str] | tuple[str, ...] = (),
        timeout: float = 0.0,
        allow_during_agent: bool | None = None,
        model: str = "",
    ) -> HelperLease:
        role = (role or "helper").strip().lower()
        files = tuple(p for p in (normalize_path(f) for f in target_files) if p)
        if allow_during_agent is None:
            allow_during_agent = role not in WRITE_ROLES
        deadline = time.monotonic() + max(0.0, float(timeout or 0.0))
        with self._cond:
            self._expire_helpers_locked()
            if key and key in self._inflight:
                raise DuplicateInferenceError(key)
            while True:
                conflict_owner = ""
                for path in files:
                    owners = self._locks.get(path)
                    if owners:
                        # A write helper must not touch files owned by any
                        # other agent/helper; a read helper has no targets.
                        conflict_owner = next(iter(owners))
                        break
                agent_busy = bool(self._tasks)
                if not conflict_owner and not (agent_busy and not allow_during_agent):
                    break
                if time.monotonic() >= deadline:
                    if conflict_owner:
                        raise FileLockConflict(files[0] if files else "", conflict_owner)
                    raise HelperUnavailable("Kilo task is active; helper request deferred")
                self._cond.wait(timeout=min(0.05, max(0.0, deadline - time.monotonic())))
            token = uuid.uuid4().hex[:12]
            owner = f"helper:{token}"
            # A same-owner lock is impossible for a fresh token, so any lock
            # here is a conflict -> checked above.
            for path in files:
                self._locks.setdefault(path, {})[owner] = 1
            lease = HelperLease(
                token=token,
                role=role,
                key=key,
                target_files=files,
                created_at=time.monotonic(),
                expires_at=time.monotonic() + self._helper_ttl,
                model=model,
            )
            self._helpers[token] = lease
            if key:
                self._inflight[key] = token
            self._cond.notify_all()
            return lease

    @contextmanager
    def helper(self, role: str, **kwargs: Any) -> Iterator[HelperLease]:
        lease = self.acquire_helper(role, **kwargs)
        try:
            yield lease
        finally:
            self.release_helper(lease.token)

    def release_helper(self, token: str, *, cancelled: bool = False) -> bool:
        with self._cond:
            lease = self._helpers.pop(token, None)
            if lease is None:
                return False
            if cancelled:
                lease.cancel()
                self._cancelled_tokens.add(token)
            if lease.key and self._inflight.get(lease.key) == token:
                self._inflight.pop(lease.key, None)
            owner = f"helper:{token}"
            self._unlock_owner_locked(owner)
            self._cond.notify_all()
            return True

    def cancel_helper(self, token: str) -> bool:
        with self._cond:
            lease = self._helpers.get(token)
            if lease is None:
                return False
            lease.cancel()
            self._cancelled_tokens.add(token)
            return True

    def cancel_all_helpers(self) -> int:
        with self._cond:
            tokens = list(self._helpers)
            for token in tokens:
                self._helpers[token].cancel()
                self._cancelled_tokens.add(token)
            return len(tokens)

    def cancel_helpers_by_role(self, role: str) -> int:
        """Cancel active helper leases with the given role (e.g. ghost_text)."""
        wanted = (role or "").strip().lower()
        if not wanted:
            return 0
        with self._cond:
            tokens = [token for token, lease in self._helpers.items() if lease.role == wanted]
            for token in tokens:
                lease = self._helpers[token]
                lease.cancel()
                self._cancelled_tokens.add(token)
            return len(tokens)

    def helper_for_role(self, role: str) -> list[HelperLease]:
        wanted = (role or "").strip().lower()
        with self._cond:
            return [lease for lease in self._helpers.values() if lease.role == wanted]

    def helper_cancelled(self, token: str) -> bool:
        with self._cond:
            lease = self._helpers.get(token)
            if lease is not None:
                return lease.cancelled.is_set()
            return token in self._cancelled_tokens

    def has_active_helper(self, key: str = "") -> bool:
        with self._cond:
            if key:
                return key in self._inflight
            return bool(self._helpers)

    def active_helpers(self) -> list[HelperLease]:
        with self._cond:
            return list(self._helpers.values())

    def _expire_helpers_locked(self) -> list[str]:
        expired = [token for token, lease in self._helpers.items() if lease.expired]
        for token in expired:
            lease = self._helpers.pop(token)
            lease.cancel()
            self._cancelled_tokens.add(token)
            if lease.key and self._inflight.get(lease.key) == token:
                self._inflight.pop(lease.key, None)
            self._unlock_owner_locked(f"helper:{token}")
        return expired

    def stats(self) -> dict[str, Any]:
        with self._cond:
            return {
                "active_tasks": len(self._tasks),
                "helpers": len(self._helpers),
                "locked_paths": len(self._locks),
            }

    def shutdown(self) -> None:
        with self._cond:
            for token in list(self._helpers):
                self._helpers[token].cancel()
            self._helpers.clear()
            self._inflight.clear()
            self._locks.clear()
            self._tasks.clear()
            self._workspace_leases.clear()
            for request in self._queue:
                request.state = ArbitrationOutcome.CANCELLED
                request.reason = "application shutdown"
            self._queue.clear()
            self._cond.notify_all()


def extract_event_paths(event: Any) -> list[str]:
    """Best-effort structured file paths from an ACP tool-call event."""
    raw_input = getattr(event, "raw_input", None)
    if raw_input is None:
        data = getattr(event, "data", None)
        if isinstance(data, dict):
            raw_input = data.get("rawInput")
    return extract_paths(raw_input)


def extract_paths(payload: Any, *, _depth: int = 0) -> list[str]:
    if payload is None or _depth > 4:
        return []
    found: list[str] = []
    if isinstance(payload, dict):
        for key in _FILE_KEYS:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                found.append(value.strip())
        for key in _FILE_LIST_KEYS:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                found.append(value.strip())
            elif isinstance(value, (list, tuple)):
                for item in value:
                    if isinstance(item, str) and item.strip():
                        found.append(item.strip())
                    elif isinstance(item, dict):
                        found.extend(extract_paths(item, _depth=_depth + 1))
        for value in payload.values():
            if isinstance(value, dict):
                found.extend(extract_paths(value, _depth=_depth + 1))
    elif isinstance(payload, (list, tuple)):
        for item in payload:
            found.extend(extract_paths(item, _depth=_depth + 1))
    # De-duplicate while preserving order.
    seen: set[str] = set()
    out: list[str] = []
    for path in found:
        if path not in seen:
            seen.add(path)
            out.append(path)
    return out
