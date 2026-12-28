"""Single authoritative registry of live Kilo ACP process/session ownership.

It tracks only runtime-confirmed ownership; persisted session IDs are never
promoted to READY after a restart, and process handles are never persisted.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any


class SessionLifecycleState(StrEnum):
    STARTING = "starting"
    INITIALIZING = "initializing"
    READY = "ready"
    PROMPT_RUNNING = "prompt_running"
    WAITING_FOR_PERMISSION = "waiting_for_permission"
    CANCELLING = "cancelling"
    COMPLETED = "completed"
    FAILED = "failed"
    TERMINATED = "terminated"
    INVALIDATED = "invalidated"
    UNKNOWN = "unknown"


_ACTIVE_STATES = {
    SessionLifecycleState.STARTING,
    SessionLifecycleState.INITIALIZING,
    SessionLifecycleState.READY,
    SessionLifecycleState.PROMPT_RUNNING,
    SessionLifecycleState.WAITING_FOR_PERMISSION,
    SessionLifecycleState.CANCELLING,
}
_TERMINAL_STATES = {
    SessionLifecycleState.COMPLETED,
    SessionLifecycleState.FAILED,
    SessionLifecycleState.TERMINATED,
    SessionLifecycleState.INVALIDATED,
}


@dataclass
class ACPSessionRegistration:
    registration_id: str
    acp_session_id: str
    workspace_root: str
    task_id: str = ""
    conversation_id: str = ""
    process_id: int = 0
    worker_id: str = ""
    model: str = ""
    provider: str = ""
    execution_generation: int = 0
    state: SessionLifecycleState = SessionLifecycleState.STARTING
    valid: bool = True
    invalidation_reason: str = ""
    cancellation_requested: bool = False
    termination_reason: str = ""
    last_event: str = ""
    last_event_at: float = 0.0
    created_at: float = 0.0
    last_activity_at: float = 0.0
    runtime_confirmed: bool = False

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "registration_id": self.registration_id,
            "acp_session_id": self.acp_session_id,
            "workspace_root": self.workspace_root,
            "task_id": self.task_id,
            "conversation_id": self.conversation_id,
            "process_id": self.process_id,
            "worker_id": self.worker_id,
            "model": self.model,
            "provider": self.provider,
            "execution_generation": self.execution_generation,
            "state": self.state.value,
            "valid": self.valid,
            "invalidation_reason": self.invalidation_reason,
            "cancellation_requested": self.cancellation_requested,
            "termination_reason": self.termination_reason,
            "last_event": self.last_event,
            "last_event_at": self.last_event_at,
            "created_at": self.created_at,
            "last_activity_at": self.last_activity_at,
            "runtime_confirmed": self.runtime_confirmed,
        }

    @classmethod
    def from_persisted_dict(cls, raw: dict[str, Any]) -> ACPSessionRegistration:
        if not isinstance(raw, dict):
            raise ValueError("Persisted ACP session must be an object")
        registration_id = str(raw.get("registration_id") or "").strip()
        workspace_root = str(raw.get("workspace_root") or "").strip()
        if not registration_id or not workspace_root:
            raise ValueError("Persisted ACP session lacks identity")
        state = SessionLifecycleState(
            str(raw.get("state") or SessionLifecycleState.UNKNOWN.value)
        )
        record = cls(
            registration_id=registration_id,
            acp_session_id=str(raw.get("acp_session_id") or ""),
            workspace_root=workspace_root,
            task_id=str(raw.get("task_id") or ""),
            conversation_id=str(raw.get("conversation_id") or ""),
            process_id=0,
            worker_id=str(raw.get("worker_id") or ""),
            model=str(raw.get("model") or ""),
            provider=str(raw.get("provider") or ""),
            execution_generation=int(raw.get("execution_generation") or 0),
            state=state,
            valid=False,
            invalidation_reason="persisted session cannot survive application restart",
            last_event=str(raw.get("last_event") or ""),
            last_event_at=float(raw.get("last_event_at") or 0.0),
            created_at=float(raw.get("created_at") or 0.0),
            last_activity_at=float(raw.get("last_activity_at") or 0.0),
            runtime_confirmed=False,
        )
        if state in _ACTIVE_STATES:
            record.state = SessionLifecycleState.INVALIDATED
            record.invalidation_reason = "session was active before application restart"
        return record


@dataclass
class ACPEventRecord:
    sequence_id: str
    event_type: str
    registration_id: str
    acp_session_id: str
    task_id: str
    workspace_root: str
    execution_generation: int
    accepted: bool
    reason: str = ""
    timestamp: float = 0.0

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "sequence_id": self.sequence_id,
            "event_type": self.event_type,
            "registration_id": self.registration_id,
            "acp_session_id": self.acp_session_id,
            "task_id": self.task_id,
            "workspace_root": self.workspace_root,
            "execution_generation": self.execution_generation,
            "accepted": self.accepted,
            "reason": self.reason,
            "timestamp": self.timestamp,
        }


class ACPSessionRegistryError(RuntimeError):
    """Base registry error."""


class DuplicateACPSessionError(ACPSessionRegistryError):
    """An active registration already owns the same process/session."""


class ACPSessionOwnershipError(ACPSessionRegistryError):
    """The registration is not valid for the attempted operation."""


class LiveACPSessionRegistry:
    """Bounded, thread-safe registry for live Kilo ACP sessions."""

    def __init__(
        self,
        *,
        workflow_store: Any | None = None,
        max_registrations: int = 200,
        max_events: int = 500,
        clock: Any | None = None,
    ) -> None:
        self._workflow_store = workflow_store
        self._max_registrations = max(10, int(max_registrations))
        self._max_events = max(50, int(max_events))
        self._clock = clock or time.time
        self._lock = threading.RLock()
        self._registrations: dict[str, ACPSessionRegistration] = {}
        self._events: list[ACPEventRecord] = []
        self._seen_sequences: set[str] = set()
        self._generations: dict[str, int] = {}
        self.last_persistence_error = ""
        self.recovery_issues: list[str] = []
        self._load_persisted()

    def _load_persisted(self) -> None:
        store = self._workflow_store
        if store is None:
            return
        try:
            section = store.get_workflow_section("acp_sessions")
        except Exception as exc:
            self.recovery_issues.append(f"ACP session metadata unavailable: {exc}")
            return
        if section is None:
            return
        items = section.get("sessions") if isinstance(section, dict) else None
        if not isinstance(items, list):
            self.recovery_issues.append("ACP session metadata is malformed")
            return
        for raw in items[-self._max_registrations:]:
            try:
                record = ACPSessionRegistration.from_persisted_dict(raw)
            except Exception as exc:
                self.recovery_issues.append(f"Persisted ACP session rejected: {exc}")
                continue
            self._registrations[record.registration_id] = record
            if record.task_id:
                self._generations[record.task_id] = max(
                    self._generations.get(record.task_id, 0),
                    record.execution_generation,
                )
        events = section.get("events") if isinstance(section, dict) else []
        if isinstance(events, list):
            for raw in events[-self._max_events:]:
                if not isinstance(raw, dict):
                    continue
                try:
                    event = ACPEventRecord(
                        sequence_id=str(raw.get("sequence_id") or ""),
                        event_type=str(raw.get("event_type") or ""),
                        registration_id=str(raw.get("registration_id") or ""),
                        acp_session_id=str(raw.get("acp_session_id") or ""),
                        task_id=str(raw.get("task_id") or ""),
                        workspace_root=str(raw.get("workspace_root") or ""),
                        execution_generation=int(raw.get("execution_generation") or 0),
                        accepted=bool(raw.get("accepted")),
                        reason=str(raw.get("reason") or ""),
                        timestamp=float(raw.get("timestamp") or 0.0),
                    )
                except Exception:
                    continue
                self._events.append(event)
                if event.sequence_id:
                    self._seen_sequences.add(event.sequence_id)
        self._trim_locked()

    def _persist(self) -> None:
        store = self._workflow_store
        if store is None:
            return
        try:
            payload = {
                "version": 1,
                "sessions": [
                    item.to_safe_dict()
                    for item in sorted(
                        self._registrations.values(),
                        key=lambda value: value.created_at,
                    )[-self._max_registrations:]
                ],
                "events": [event.to_safe_dict() for event in self._events[-self._max_events:]],
            }
            store.save_workflow_section("acp_sessions", payload)
            self.last_persistence_error = ""
        except Exception as exc:
            self.last_persistence_error = str(exc)

    def _trim_locked(self) -> None:
        while len(self._registrations) > self._max_registrations:
            removable = sorted(
                (
                    item
                    for item in self._registrations.values()
                    if item.state not in _ACTIVE_STATES
                ),
                key=lambda value: value.created_at,
            )
            if not removable:
                break
            self._registrations.pop(removable[0].registration_id, None)
        if len(self._events) > self._max_events:
            removed = self._events[: len(self._events) - self._max_events]
            self._events = self._events[-self._max_events:]
            for event in removed:
                self._seen_sequences.discard(event.sequence_id)

    def _require_active(self, registration_id: str) -> ACPSessionRegistration:
        record = self._registrations.get(str(registration_id or ""))
        if record is None:
            raise ACPSessionRegistryError("Unknown ACP session registration")
        if not record.valid or record.state in {
            SessionLifecycleState.TERMINATED,
            SessionLifecycleState.INVALIDATED,
        }:
            raise ACPSessionOwnershipError("ACP session registration is no longer live")
        return record

    def next_generation(self, task_id: str) -> int:
        with self._lock:
            key = str(task_id or "")
            generation = self._generations.get(key, 0) + 1
            self._generations[key] = generation
            return generation

    def current_generation(self, task_id: str) -> int:
        with self._lock:
            return self._generations.get(str(task_id or ""), 0)

    def register_session(
        self,
        *,
        workspace_root: str | Path,
        task_id: str = "",
        conversation_id: str = "",
        process_id: int = 0,
        worker_id: str = "",
        model: str = "",
        provider: str = "",
        acp_session_id: str = "",
        execution_generation: int | None = None,
        prefix: str = "acp",
    ) -> ACPSessionRegistration:
        workspace = str(Path(workspace_root).resolve())
        with self._lock:
            for existing in self._registrations.values():
                if existing.state not in _ACTIVE_STATES:
                    continue
                if (
                    process_id
                    and existing.process_id == int(process_id)
                    and (not acp_session_id or existing.acp_session_id == acp_session_id)
                ):
                    raise DuplicateACPSessionError(
                        "An active ACP session already owns this process/session"
                    )
                if (
                    acp_session_id
                    and existing.acp_session_id == acp_session_id
                ):
                    raise DuplicateACPSessionError(
                        "An active ACP session already owns this session identifier"
                    )
            generation = (
                int(execution_generation)
                if execution_generation is not None
                else self.next_generation(task_id or worker_id or prefix)
            )
            now = float(self._clock())
            record = ACPSessionRegistration(
                registration_id=f"reg_{uuid.uuid4().hex[:12]}",
                acp_session_id=str(acp_session_id or ""),
                workspace_root=workspace,
                task_id=str(task_id or ""),
                conversation_id=str(conversation_id or ""),
                process_id=max(0, int(process_id or 0)),
                worker_id=str(worker_id or ""),
                model=str(model or ""),
                provider=str(provider or ""),
                execution_generation=generation,
                state=SessionLifecycleState.STARTING,
                created_at=now,
                last_activity_at=now,
            )
            self._registrations[record.registration_id] = record
            self._trim_locked()
            self._persist()
            return record

    def confirm_process(self, registration_id: str, process_id: int) -> ACPSessionRegistration:
        with self._lock:
            record = self._require_active(registration_id)
            if process_id and record.process_id and record.process_id != int(process_id):
                raise ACPSessionOwnershipError("Process identity does not match registration")
            if process_id:
                record.process_id = int(process_id)
            record.state = SessionLifecycleState.INITIALIZING
            record.last_activity_at = float(self._clock())
            self._persist()
            return record

    def attach_acp_session(
        self, registration_id: str, acp_session_id: str
    ) -> ACPSessionRegistration:
        with self._lock:
            record = self._require_active(registration_id)
            sid = str(acp_session_id or "").strip()
            if not sid:
                raise ACPSessionOwnershipError("ACP session identifier is required")
            for existing in self._registrations.values():
                if (
                    existing.registration_id != registration_id
                    and existing.state in _ACTIVE_STATES
                    and existing.acp_session_id == sid
                ):
                    raise DuplicateACPSessionError(
                        "Another active registration owns this ACP session identifier"
                    )
            record.acp_session_id = sid
            record.last_activity_at = float(self._clock())
            self._persist()
            return record

    def mark_ready(
        self, registration_id: str, *, runtime_confirmed: bool
    ) -> ACPSessionRegistration:
        if not runtime_confirmed:
            raise ACPSessionOwnershipError(
                "A session cannot become READY without runtime confirmation"
            )
        with self._lock:
            record = self._require_active(registration_id)
            record.runtime_confirmed = True
            record.state = SessionLifecycleState.READY
            record.last_activity_at = float(self._clock())
            self._persist()
            return record

    def mark_prompt_running(self, registration_id: str) -> ACPSessionRegistration:
        with self._lock:
            record = self._require_active(registration_id)
            if not record.runtime_confirmed:
                raise ACPSessionOwnershipError("Session has not been runtime confirmed")
            record.state = SessionLifecycleState.PROMPT_RUNNING
            record.last_event = "PromptStarted"
            record.last_event_at = float(self._clock())
            record.last_activity_at = record.last_event_at
            self._persist()
            return record

    def mark_waiting_for_permission(
        self, registration_id: str
    ) -> ACPSessionRegistration:
        with self._lock:
            record = self._require_active(registration_id)
            record.state = SessionLifecycleState.WAITING_FOR_PERMISSION
            record.last_event = "PermissionRequested"
            record.last_event_at = float(self._clock())
            record.last_activity_at = record.last_event_at
            self._persist()
            return record

    def request_cancel(
        self, registration_id: str, reason: str = "cancelled by user"
    ) -> ACPSessionRegistration:
        with self._lock:
            record = self._require_active(registration_id)
            record.cancellation_requested = True
            record.state = SessionLifecycleState.CANCELLING
            record.termination_reason = str(reason or "")
            record.last_event = "CancellationRequested"
            record.last_event_at = float(self._clock())
            record.last_activity_at = record.last_event_at
            self._persist()
            return record

    def mark_prompt_completed(
        self, registration_id: str, *, cancelled: bool = False
    ) -> ACPSessionRegistration:
        with self._lock:
            record = self._require_active(registration_id)
            record.state = (
                SessionLifecycleState.CANCELLING
                if cancelled
                else SessionLifecycleState.COMPLETED
            )
            record.last_event = "PromptCompleted"
            record.last_event_at = float(self._clock())
            record.last_activity_at = record.last_event_at
            if not cancelled:
                record.last_activity_at = record.last_event_at
            self._persist()
            return record

    def mark_process_exit(
        self, registration_id: str, *, reason: str = "process exited"
    ) -> ACPSessionRegistration:
        with self._lock:
            record = self._registrations.get(str(registration_id or ""))
            if record is None:
                raise ACPSessionRegistryError("Unknown ACP session registration")
            if record.state in {
                SessionLifecycleState.TERMINATED,
                SessionLifecycleState.INVALIDATED,
            }:
                return record
            # Process exit never implies successful prompt completion.
            record.state = SessionLifecycleState.TERMINATED
            record.valid = False
            record.termination_reason = str(reason or "process exited")
            record.last_event = "ProcessExited"
            record.last_event_at = float(self._clock())
            record.last_activity_at = record.last_event_at
            self._persist()
            return record

    def invalidate(
        self,
        registration_id: str,
        reason: str,
        *,
        state: SessionLifecycleState = SessionLifecycleState.INVALIDATED,
    ) -> ACPSessionRegistration:
        with self._lock:
            record = self._registrations.get(str(registration_id or ""))
            if record is None:
                raise ACPSessionRegistryError("Unknown ACP session registration")
            if record.state in {
                SessionLifecycleState.TERMINATED,
                SessionLifecycleState.INVALIDATED,
            }:
                return record
            record.state = state
            record.valid = False
            record.invalidation_reason = str(reason or "session no longer valid")
            record.termination_reason = record.invalidation_reason
            record.last_activity_at = float(self._clock())
            self._trim_locked()
            self._persist()
            return record

    def invalidate_task_sessions(
        self, task_id: str, reason: str
    ) -> list[ACPSessionRegistration]:
        results: list[ACPSessionRegistration] = []
        with self._lock:
            for record in list(self._registrations.values()):
                if (
                    record.task_id == str(task_id or "")
                    and record.state in _ACTIVE_STATES | {SessionLifecycleState.COMPLETED}
                ):
                    results.append(self.invalidate(record.registration_id, reason))
        return results

    def invalidate_for_workspace_change(
        self, new_workspace_root: str | Path
    ) -> list[ACPSessionRegistration]:
        new_root = str(Path(new_workspace_root).resolve())
        results: list[ACPSessionRegistration] = []
        with self._lock:
            for record in list(self._registrations.values()):
                if record.workspace_root != new_root and record.state in _ACTIVE_STATES:
                    results.append(
                        self.invalidate(
                            record.registration_id,
                            "workspace changed while session was active",
                        )
                    )
        return results

    def record_event(
        self,
        registration_id: str,
        event_type: str,
        *,
        task_id: str | None = None,
        workspace_root: str | Path | None = None,
        execution_generation: int | None = None,
        acp_session_id: str | None = None,
        sequence_id: str = "",
    ) -> tuple[bool, str]:
        """Validate/correlate an ACP event and append bounded telemetry."""
        now = float(self._clock())
        with self._lock:
            record = self._registrations.get(str(registration_id or ""))
            reason = ""
            accepted = False
            if record is None:
                reason = "unknown session registration"
            elif not record.valid or record.state in {
                SessionLifecycleState.TERMINATED,
                SessionLifecycleState.INVALIDATED,
                SessionLifecycleState.UNKNOWN,
            }:
                reason = "session is not live"
            elif not record.runtime_confirmed:
                reason = "session is not runtime confirmed"
            elif task_id is not None and str(task_id) != record.task_id:
                reason = "task identity mismatch"
            elif workspace_root is not None and str(
                Path(workspace_root).resolve()
            ) != record.workspace_root:
                reason = "workspace identity mismatch"
            elif execution_generation is not None and int(execution_generation) != record.execution_generation:
                reason = "obsolete execution generation"
            elif acp_session_id and record.acp_session_id and str(acp_session_id) != record.acp_session_id:
                reason = "ACP session identity mismatch"
            else:
                seq = str(sequence_id or "").strip()
                if seq and seq in self._seen_sequences:
                    reason = "duplicate event"
                else:
                    accepted = True
                    if seq:
                        self._seen_sequences.add(seq)
                    record.last_event = str(event_type or "event")
                    record.last_event_at = now
                    record.last_activity_at = now
                    if event_type in {
                        "TaskCancelled",
                        "CancellationConfirmed",
                    }:
                        record.cancellation_requested = True
                        record.state = SessionLifecycleState.CANCELLING
                    elif event_type in {"PermissionRequested"}:
                        record.state = SessionLifecycleState.WAITING_FOR_PERMISSION
                    elif event_type in {
                        "AssistantMessageReceived",
                        "ToolCallStarted",
                        "ToolCallCompleted",
                        "PromptStarted",
                    }:
                        record.state = SessionLifecycleState.PROMPT_RUNNING
            event = ACPEventRecord(
                sequence_id=str(sequence_id or ""),
                event_type=str(event_type or ""),
                registration_id=str(registration_id or ""),
                acp_session_id=str(acp_session_id or ""),
                task_id=str(task_id if task_id is not None else (record.task_id if record else "")),
                workspace_root=str(
                    Path(workspace_root).resolve()
                    if workspace_root is not None
                    else (record.workspace_root if record else "")
                ),
                execution_generation=int(
                    execution_generation
                    if execution_generation is not None
                    else (record.execution_generation if record else 0)
                ),
                accepted=accepted,
                reason=reason,
                timestamp=now,
            )
            self._events.append(event)
            self._trim_locked()
            self._persist()
            return accepted, reason

    def get(self, registration_id: str) -> ACPSessionRegistration | None:
        with self._lock:
            return self._registrations.get(str(registration_id or ""))

    def list_registrations(self) -> list[ACPSessionRegistration]:
        with self._lock:
            return sorted(
                self._registrations.values(),
                key=lambda value: value.created_at,
                reverse=True,
            )

    def list_active(self, task_id: str = "") -> list[ACPSessionRegistration]:
        with self._lock:
            return [
                record
                for record in self._registrations.values()
                if record.valid
                and record.state in _ACTIVE_STATES
                and (not task_id or record.task_id == str(task_id))
            ]

    def latest_for_task(self, task_id: str) -> ACPSessionRegistration | None:
        with self._lock:
            matches = [
                record
                for record in self._registrations.values()
                if record.task_id == str(task_id or "")
            ]
            if not matches:
                return None
            matches.sort(
                key=lambda value: (value.created_at, value.execution_generation),
                reverse=True,
            )
            return matches[0]

    def is_live_session(self, acp_session_id: str) -> bool:
        with self._lock:
            return any(
                record.valid
                and record.state in _ACTIVE_STATES
                and record.runtime_confirmed
                and record.acp_session_id == str(acp_session_id or "")
                for record in self._registrations.values()
            )

    def event_history(self, registration_id: str = "") -> list[ACPEventRecord]:
        with self._lock:
            if registration_id:
                return [
                    event
                    for event in self._events
                    if event.registration_id == str(registration_id)
                ]
            return list(self._events)

    def begin_continuation(
        self,
        *,
        task_id: str,
        workspace_root: str | Path,
        actor: str = "user",
        conversation_id: str = "",
        model: str = "",
    ) -> ACPSessionRegistration:
        if actor != "user":
            raise ACPSessionOwnershipError(
                "Only an explicit user action may begin a continuation session"
            )
        workspace = str(Path(workspace_root).resolve())
        with self._lock:
            existing = self.latest_for_task(task_id)
            if existing is not None and existing.state in _ACTIVE_STATES:
                self.invalidate(
                    existing.registration_id,
                    "superseded by explicit continuation",
                )
        return self.register_session(
            workspace_root=workspace,
            task_id=task_id,
            conversation_id=conversation_id,
            model=model,
            prefix="continuation",
        )

    def shutdown(self) -> int:
        changed = 0
        with self._lock:
            for record in list(self._registrations.values()):
                if record.state in _ACTIVE_STATES:
                    self.invalidate(record.registration_id, "application shutdown")
                    changed += 1
        self._persist()
        return changed


def build_continuation_context(
    task: Any,
    plan: Any | None,
    change_set: Any | None,
    recovery: Any | None,
    *,
    workspace_facts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bounded context built only from validated durable records."""
    context: dict[str, Any] = {
        "continuation": True,
        "new_acp_session_required": True,
        "task_id": str(getattr(task, "task_id", "") or ""),
        "workspace_root": str(getattr(task, "workspace_root", "") or ""),
        "objective": str(getattr(task, "request_summary", "") or "")[:1000],
        "task_state": str(
            getattr(getattr(task, "state", ""), "value", getattr(task, "state", ""))
        ),
        "plan": None,
        "steps": [],
        "proposal_status": "",
        "recovery_classification": "",
        "provenance": ["durable task record"],
    }
    if plan is not None:
        context["plan"] = {
            "plan_id": plan.plan_id,
            "revision": plan.revision,
            "title": plan.title,
            "objective": plan.objective,
            "files_expected_changed": list(plan.files_expected_changed),
            "user_decision": plan.user_decision.value,
        }
        context["steps"] = [
            {
                "step_id": step.step_id,
                "order": step.order,
                "description": step.description,
                "dependencies": list(step.dependencies),
                "status": step.status.value,
            }
            for step in plan.steps
        ]
        context["provenance"].append("accepted implementation plan record")
    if change_set is not None:
        context["proposal_status"] = str(
            getattr(
                getattr(change_set, "state", ""),
                "value",
                getattr(change_set, "state", ""),
            )
        )
        context["change_set_id"] = str(getattr(change_set, "change_set_id", "") or "")
        context["provenance"].append("change set record")
    if recovery is not None:
        context["recovery_classification"] = str(
            getattr(
                getattr(recovery, "classification", ""),
                "value",
                getattr(recovery, "classification", ""),
            )
        )
        context["provenance"].append("recovery classification")
    if workspace_facts:
        sanitized = {
            str(key): value
            for key, value in workspace_facts.items()
            if isinstance(value, (str, int, float, bool))
        }
        context["workspace_facts"] = sanitized
        context["provenance"].append("current workspace facts")
    return context


def continuation_context_prefix(context: dict[str, Any]) -> str:
    """Render bounded context for an explicit user-initiated turn."""
    if not context:
        return ""
    lines = [
        "[KALI continuation context — this is a new ACP session, not a restored live session]",
        f"Task: {context.get('task_id', '')}",
        f"Workspace: {context.get('workspace_root', '')}",
        f"Original objective: {context.get('objective', '')}",
    ]
    plan = context.get("plan")
    if isinstance(plan, dict):
        lines.append(
            f"Accepted plan: {plan.get('plan_id', '')} revision {plan.get('revision', 0)} "
            f"({plan.get('title', '')})"
        )
        if plan.get("files_expected_changed"):
            lines.append(
                "Authorized files: " + ", ".join(plan["files_expected_changed"])
            )
    if context.get("proposal_status"):
        lines.append(f"Existing change set status: {context['proposal_status']}")
    lines.append("Provenance: " + ", ".join(context.get("provenance", [])))
    return "\n".join(lines)[:8000]
