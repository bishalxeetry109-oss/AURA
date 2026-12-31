"""Single authority for coding-agent activity, file locks and workspace leases.

Kilo ACP remains the autonomous coding agent. The coordinator tracks active
task registrations, file locks and workspace leases so that:

* a second task cannot take the file an active one is editing;
* locks are released when a task finishes or is cancelled;
* workspace arbitration stays bounded by a queue size and timeout.

The coordinator is Qt-free and thread-safe so services and workers can use it
from any thread.
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

_FILE_KEYS = ("path", "file_path", "filePath", "abs_path", "absolute_path", "target_file", "filename")
_FILE_LIST_KEYS = ("paths", "files", "file_paths", "changed_files")

class CoordinatorError(RuntimeError):
    """Base error for coordination conflicts."""

class FileLockConflict(CoordinatorError):
    """The requested file is currently owned by another agent task."""

    def __init__(self, path: str, owner: str) -> None:
        self.path = path
        self.owner = owner
        super().__init__(f"File is locked by {owner or 'another task'}: {path}")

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

def normalize_path(path: str | os.PathLike[str], cwd: str | os.PathLike[str] | None = None) -> str:
    raw = os.fspath(path or "")
    if not raw:
        return ""
    if cwd and not os.path.isabs(raw):
        raw = os.path.join(os.fspath(cwd), raw)
    return os.path.normcase(os.path.normpath(os.path.abspath(raw)))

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
        workflow_store: Any | None = None,
        clock: Any | None = None,
    ) -> None:
        self._cond = threading.Condition(threading.RLock())
        self._tasks: dict[str, AgentTask] = {}
        self._locks: dict[str, dict[str, int]] = {}
        self._workflow_store = workflow_store
        self._clock = clock or time.time
        self._events: list[CoordinationEvent] = []
        self._seen_event_ids: set[str] = set()
        self._max_events = 500
        self.last_telemetry_error = ""
        self.recovery_issues: list[str] = []
        self._resource_monitor: Any | None = None
        self._load_events()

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

    def orphaned_locks(self) -> dict[str, list[str]]:
        with self._cond:
            valid_owners = set(self._tasks)
            return {
                path: sorted(owner for owner in owners if owner not in valid_owners)
                for path, owners in self._locks.items()
                if any(owner not in valid_owners for owner in owners)
            }

    def release_orphaned_locks(self) -> list[str]:
        released: list[str] = []
        with self._cond:
            valid_owners = set(self._tasks)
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
                    reason="released locks without an active task owner",
                )
            return released

    def coordination_snapshot(self) -> dict[str, Any]:
        with self._cond:
            return {
                "active_tasks": [task.to_dict() for task in self._tasks.values()],
                "file_locks": {
                    path: sorted(owners) for path, owners in self._locks.items()
                },
                "orphaned_locks": self.orphaned_locks(),
                "events": [event.to_dict() for event in self._events[-100:]],
                "last_telemetry_error": self.last_telemetry_error,
                "resource_warnings": self.resource_warnings(),
            }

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
        """Models referenced by active agent tasks."""
        with self._cond:
            return {task.model for task in self._tasks.values() if task.model}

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

    def stats(self) -> dict[str, Any]:
        with self._cond:
            return {
                "active_tasks": len(self._tasks),
                "locked_paths": len(self._locks),
            }

    def shutdown(self) -> None:
        with self._cond:
            self._locks.clear()
            self._tasks.clear()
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
