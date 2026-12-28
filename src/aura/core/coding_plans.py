"""Structured implementation plans for the controlled coding workflow.

Plans describe intended work and evidence; they are never permission to write.
Only an explicit user acceptance of the current valid plan revision allows the
associated coding task to proceed to proposal generation.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from aura.core.coding_tasks import CodingTask

PLAN_TYPE = "kali_implementation_plan"
PLAN_VERSION = 1
MAX_PLAN_BYTES = 2_000_000
MAX_PLAN_STEPS = 100
MAX_PLANS = 200
_FENCE_RE = re.compile(
    r"```(?P<lang>kali-implementation-plan|json)\s*\n?(?P<body>.*?)```",
    re.DOTALL | re.IGNORECASE,
)
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class PlanError(RuntimeError):
    """Base error for plan contract and lifecycle failures."""


class PlanFormatError(PlanError):
    """The model response was not a valid versioned plan envelope."""


class PlanValidationError(PlanError):
    """A plan failed deterministic workspace or dependency validation."""


class PlanPermissionDenied(PlanError):
    """Only an explicit user action may decide a plan."""


class PlanStaleError(PlanError):
    """The plan revision or workspace is no longer current."""


class PlanStateError(PlanError):
    """The plan is not in a state that permits the requested action."""


class PlanStepStatus(StrEnum):
    PENDING = "pending"
    INSPECTING = "inspecting"
    READY_FOR_PROPOSAL = "ready_for_proposal"
    PLANNED = "planned"
    PROPOSAL_GENERATED = "proposal_generated"
    WAITING_FOR_REVIEW = "waiting_for_review"
    APPROVED = "approved"
    APPLIED = "applied"
    VERIFIED = "verified"
    REJECTED = "rejected"
    BLOCKED = "blocked"
    REQUIRES_REVISION = "requires_revision"
    FAILED = "failed"
    CANCELLED = "cancelled"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    SKIPPED = "skipped"


class ScopeValidationOutcome(StrEnum):
    VALID = "valid"
    VALID_WITH_WARNINGS = "valid_with_warnings"
    OUT_OF_SCOPE = "out_of_scope"
    STALE_PLAN = "stale_plan"
    STALE_EVIDENCE = "stale_evidence"
    INVALID_PROVENANCE = "invalid_provenance"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    REQUIRES_PLAN_REVISION = "requires_plan_revision"
    REJECTED = "rejected"


@dataclass
class ScopeValidationResult:
    outcome: ScopeValidationOutcome
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    affected_steps: list[str] = field(default_factory=list)
    affected_files: list[str] = field(default_factory=list)

    @property
    def allowed(self) -> bool:
        return self.outcome in {
            ScopeValidationOutcome.VALID,
            ScopeValidationOutcome.VALID_WITH_WARNINGS,
        }

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome.value,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "affected_steps": list(self.affected_steps),
            "affected_files": list(self.affected_files),
        }


class PlanValidationStatus(StrEnum):
    PENDING = "pending"
    VALID = "valid"
    INVALID = "invalid"
    STALE = "stale"


class PlanUserDecision(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    REVISION_REQUESTED = "revision_requested"


@dataclass
class PlanStep:
    step_id: str
    order: int
    description: str
    rationale: str = ""
    dependencies: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    expected_files: list[str] = field(default_factory=list)
    validation_criteria: list[str] = field(default_factory=list)
    status: PlanStepStatus = PlanStepStatus.PENDING

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "order": self.order,
            "description": self.description,
            "rationale": self.rationale,
            "dependencies": list(self.dependencies),
            "evidence": list(self.evidence),
            "expected_files": list(self.expected_files),
            "validation_criteria": list(self.validation_criteria),
            "status": self.status.value,
        }

    @classmethod
    def from_persisted_dict(cls, raw: dict[str, Any]) -> PlanStep:
        if not isinstance(raw, dict):
            raise PlanValidationError("Persisted plan step must be an object")
        step_id = str(raw.get("step_id") or "").strip()
        description = str(raw.get("description") or "").strip()
        if not step_id or not description:
            raise PlanValidationError("Persisted plan step lacks identity")
        return cls(
            step_id=step_id,
            order=int(raw.get("order") or 0),
            description=description,
            rationale=str(raw.get("rationale") or ""),
            dependencies=[str(v) for v in (raw.get("dependencies") or []) if str(v)],
            evidence=[str(v) for v in (raw.get("evidence") or []) if str(v)],
            expected_files=[str(v) for v in (raw.get("expected_files") or []) if str(v)],
            validation_criteria=[
                str(v) for v in (raw.get("validation_criteria") or []) if str(v)
            ],
            status=PlanStepStatus(str(raw.get("status") or PlanStepStatus.PENDING.value)),
        )


@dataclass
class ImplementationPlan:
    plan_id: str
    task_id: str
    workspace_root: str
    conversation_id: str
    session_id: str
    user_request_summary: str
    title: str
    objective: str
    steps: list[PlanStep] = field(default_factory=list)
    expected_outcome: str = ""
    validation_suggestions: list[str] = field(default_factory=list)
    files_to_inspect: list[str] = field(default_factory=list)
    files_expected_changed: list[str] = field(default_factory=list)
    unverified_assumptions: list[str] = field(default_factory=list)
    revision: int = 1
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    validation_status: PlanValidationStatus = PlanValidationStatus.PENDING
    validation_errors: list[str] = field(default_factory=list)
    user_decision: PlanUserDecision = PlanUserDecision.PENDING
    decision_actor: str = ""
    decision_at: float = 0.0
    revision_history: list[int] = field(default_factory=list)
    scope_status: str = ""
    scope_warnings: list[str] = field(default_factory=list)
    scope_errors: list[str] = field(default_factory=list)

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "task_id": self.task_id,
            "workspace_root": self.workspace_root,
            "conversation_id": self.conversation_id,
            "session_id": self.session_id,
            "user_request_summary": self.user_request_summary,
            "title": self.title,
            "objective": self.objective,
            "steps": [step.to_safe_dict() for step in self.steps],
            "expected_outcome": self.expected_outcome,
            "validation_suggestions": list(self.validation_suggestions),
            "files_to_inspect": list(self.files_to_inspect),
            "files_expected_changed": list(self.files_expected_changed),
            "unverified_assumptions": list(self.unverified_assumptions),
            "revision": self.revision,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "validation_status": self.validation_status.value,
            "validation_errors": list(self.validation_errors),
            "user_decision": self.user_decision.value,
            "decision_actor": self.decision_actor,
            "decision_at": self.decision_at,
            "revision_history": list(self.revision_history),
            "scope_status": self.scope_status,
            "scope_warnings": list(self.scope_warnings),
            "scope_errors": list(self.scope_errors),
        }

    @classmethod
    def from_persisted_dict(cls, raw: dict[str, Any]) -> ImplementationPlan:
        if not isinstance(raw, dict):
            raise PlanValidationError("Persisted plan must be an object")
        plan_id = str(raw.get("plan_id") or "").strip()
        task_id = str(raw.get("task_id") or "").strip()
        workspace_root = str(raw.get("workspace_root") or "").strip()
        if not plan_id or not task_id or not workspace_root:
            raise PlanValidationError("Persisted plan lacks identity")
        steps_raw = raw.get("steps")
        if not isinstance(steps_raw, list) or not steps_raw:
            raise PlanValidationError("Persisted plan lacks steps")
        steps = [PlanStep.from_persisted_dict(item) for item in steps_raw]
        step_ids = [step.step_id for step in steps]
        if len(set(step_ids)) != len(step_ids):
            raise PlanValidationError("Persisted plan has duplicate step identifiers")
        for step in steps:
            if any(dep not in step_ids for dep in step.dependencies):
                raise PlanValidationError("Persisted plan has an unknown step dependency")
        return cls(
            plan_id=plan_id,
            task_id=task_id,
            workspace_root=_resolved(workspace_root),
            conversation_id=str(raw.get("conversation_id") or ""),
            session_id=str(raw.get("session_id") or ""),
            user_request_summary=str(raw.get("user_request_summary") or ""),
            title=str(raw.get("title") or "Recovered implementation plan"),
            objective=str(raw.get("objective") or ""),
            steps=steps,
            expected_outcome=str(raw.get("expected_outcome") or ""),
            validation_suggestions=[
                str(v) for v in (raw.get("validation_suggestions") or []) if str(v)
            ],
            files_to_inspect=[
                str(v) for v in (raw.get("files_to_inspect") or []) if str(v)
            ],
            files_expected_changed=[
                str(v) for v in (raw.get("files_expected_changed") or []) if str(v)
            ],
            unverified_assumptions=[
                str(v) for v in (raw.get("unverified_assumptions") or []) if str(v)
            ],
            revision=max(1, int(raw.get("revision") or 1)),
            created_at=float(raw.get("created_at") or 0.0),
            updated_at=float(raw.get("updated_at") or 0.0),
            validation_status=PlanValidationStatus(
                str(raw.get("validation_status") or PlanValidationStatus.PENDING.value)
            ),
            validation_errors=[
                str(v) for v in (raw.get("validation_errors") or []) if str(v)
            ],
            user_decision=PlanUserDecision(
                str(raw.get("user_decision") or PlanUserDecision.PENDING.value)
            ),
            decision_actor=str(raw.get("decision_actor") or ""),
            decision_at=float(raw.get("decision_at") or 0.0),
            revision_history=[
                int(v) for v in (raw.get("revision_history") or []) if isinstance(v, int)
            ],
            scope_status=str(raw.get("scope_status") or ""),
            scope_warnings=[
                str(v) for v in (raw.get("scope_warnings") or []) if str(v)
            ],
            scope_errors=[str(v) for v in (raw.get("scope_errors") or []) if str(v)],
        )


def _resolved(root: str | Path) -> str:
    try:
        return str(Path(root).resolve())
    except OSError:
        return str(root)


def _close_truncated_json(text: str) -> str:
    """Best-effort close of a JSON object truncated mid-value by a small model."""
    stack: list[str] = []
    in_str = False
    escape = False
    for ch in text:
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            stack.pop()
    head = text.rstrip()
    while head.endswith(","):
        head = head[:-1].rstrip()
    suffix = '"' if in_str else ""
    return head + suffix + "".join(reversed(stack))


def _loads_fenced_json(body: str) -> dict[str, Any]:
    """Parse a fence body, tolerating trailing prose and truncated JSON objects."""
    try:
        payload = json.loads(body)
        if isinstance(payload, dict):
            return payload
    except json.JSONDecodeError:
        pass
    start = body.find("{")
    if start < 0:
        raise PlanFormatError("Malformed plan fence JSON: no JSON object found")
    candidate = body[start:]
    try:
        payload, _ = json.JSONDecoder().raw_decode(candidate)
        if isinstance(payload, dict):
            return payload
    except json.JSONDecodeError:
        pass
    try:
        payload = json.loads(_close_truncated_json(candidate))
    except json.JSONDecodeError as exc:
        raise PlanFormatError(f"Malformed plan fence JSON: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise PlanFormatError("Plan payload must be a JSON object")
    return payload


def _extract_payload(text: str) -> dict[str, Any] | None:
    raw = (text or "").lstrip("\ufeff")
    if len(raw.encode("utf-8", errors="replace")) > MAX_PLAN_BYTES:
        raise PlanFormatError("Plan response exceeds the maximum allowed size")
    stripped = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not stripped:
        return None
    fences = list(_FENCE_RE.finditer(stripped))
    candidates: list[dict[str, Any]] = []
    for match in fences:
        lang = match.group("lang").strip().lower()
        body = match.group("body").strip()
        if lang != "kali-implementation-plan" and PLAN_TYPE not in body:
            continue
        payload = _loads_fenced_json(body)
        candidates.append(payload)
    if len(candidates) > 1:
        raise PlanFormatError("Ambiguous response: multiple implementation plans found")
    if candidates:
        payload = candidates[0]
        if payload.get("type") != PLAN_TYPE:
            raise PlanFormatError("Plan is missing the kali_implementation_plan marker")
        return payload
    if stripped.startswith("```"):
        fence_body = re.sub(
            r"^```(?:[A-Za-z0-9_-]+)?\s*|\s*```$", "", stripped, flags=re.I
        ).strip()
        labeled = re.match(
            r"^(?:kali[-_ ]implementation[-_ ]plan|kali_implementation_plan)\s*:\s*",
            fence_body,
            flags=re.I,
        )
        if labeled:
            fence_body = fence_body[labeled.end():].strip()
        try:
            payload = _loads_fenced_json(fence_body)
        except PlanFormatError:
            payload = None
        if payload is not None and payload.get("type") == PLAN_TYPE:
            return payload
    if stripped.startswith("{"):
        # Local models often return the envelope as bare JSON without a fence;
        # the proposal parser accepts that shape too. Only a complete object
        # carrying the explicit plan type is accepted (fields are still
        # validated by the schema below).
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and payload.get("type") == PLAN_TYPE:
            return payload
    if PLAN_TYPE in stripped:
        raise PlanFormatError(
            "Malformed implementation plan: expected one fenced kali-implementation-plan JSON object"
        )
    return None


def _require_str(payload: dict[str, Any], key: str, *, allow_empty: bool = False) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise PlanFormatError(f"Plan field '{key}' must be a non-empty string")
    return value.strip()


def _string_list(payload: dict[str, Any], key: str) -> list[str]:
    value = payload.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise PlanFormatError(f"Plan field '{key}' must be a list of strings")
    return [item.strip() for item in value if item.strip()]


def _payload_to_steps(payload: dict[str, Any]) -> list[PlanStep]:
    raw_steps = payload.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise PlanFormatError("Implementation plan requires a non-empty steps list")
    if len(raw_steps) > MAX_PLAN_STEPS:
        raise PlanFormatError(f"Implementation plan exceeds {MAX_PLAN_STEPS} steps")
    steps: list[PlanStep] = []
    for index, raw in enumerate(raw_steps):
        if not isinstance(raw, dict):
            raise PlanFormatError(f"Plan step #{index + 1} must be an object")
        status_raw = str(raw.get("status", "pending") or "pending")
        try:
            status = PlanStepStatus(status_raw)
        except ValueError as exc:
            raise PlanFormatError(f"Unknown plan step status: {status_raw}") from exc
        order = raw.get("order", index + 1)
        if isinstance(order, bool) or not isinstance(order, int):
            raise PlanFormatError(f"Plan step #{index + 1} order must be an integer")
        steps.append(
            PlanStep(
                step_id=_require_str(raw, "step_id"),
                order=order,
                description=_require_str(raw, "description"),
                rationale=str(raw.get("rationale", "") or "").strip(),
                dependencies=_string_list(raw, "dependencies"),
                evidence=_string_list(raw, "evidence"),
                expected_files=_string_list(raw, "expected_files"),
                validation_criteria=_string_list(raw, "validation_criteria"),
                status=status,
            )
        )
    return sorted(steps, key=lambda step: (step.order, step.step_id))


_EVIDENCE_LOCATION_RE = re.compile(
    r"(?:\s+lines?\s+\d+(?:\s*-\s*\d+)?|\s*:\d+(?::\d+)?|\s+#L\d+(?:-L?\d+)?)\s*$",
    re.IGNORECASE,
)


def _normalize_evidence_path(value: str) -> str:
    """Strip a trailing ``line N`` / ``:N`` / ``#LN`` annotation from an evidence reference."""
    text = str(value or "").strip()
    return _EVIDENCE_LOCATION_RE.sub("", text).strip() or text


def _evidence_is_path_like(value: str) -> bool:
    """True when an evidence reference names a file rather than describing a check."""
    text = _normalize_evidence_path(value)
    return bool(text) and not any(ch.isspace() for ch in text)


def _safe_relative(root: Path, raw: str, *, must_exist: bool = False) -> str:
    value = str(raw or "").strip()
    if not value:
        raise PlanValidationError("Plan path is empty")
    candidate = Path(value)
    if candidate.is_absolute():
        raise PlanValidationError(f"Plan path must be workspace-relative: {value}")
    try:
        target = (root / candidate).resolve()
        rel = target.relative_to(root).as_posix()
    except (OSError, ValueError) as exc:
        raise PlanValidationError(f"Plan path is outside the workspace: {value}") from exc
    if rel in {"", "."}:
        raise PlanValidationError(f"Plan path does not target a file: {value}")
    current = root
    for part in Path(value).parts:
        current = current / part
        if current.is_symlink():
            raise PlanValidationError(f"Plan path cannot be a symbolic link: {value}")
    if must_exist and (not target.exists() or not target.is_file()):
        raise PlanValidationError(f"Plan evidence path does not exist: {rel}")
    return rel


def _normalize_inspected(inspected_files: Iterable[str]) -> set[str]:
    out: set[str] = set()
    for item in inspected_files or []:
        raw = str(item or "").strip()
        if raw:
            out.add(raw.replace("\\", "/").lstrip("./"))
            try:
                out.add(str(Path(raw).resolve()))
            except OSError:
                pass
    return out


def validate_plan_against_workspace(
    plan: ImplementationPlan,
    *,
    task: CodingTask,
    inspected_files: Iterable[str],
    max_files: int = 64,
) -> ImplementationPlan:
    """Validate evidence, dependencies, paths and change-set scope."""
    errors: list[str] = []
    root = Path(plan.workspace_root).resolve()
    if plan.task_id != task.task_id:
        errors.append("Plan belongs to a different coding task")
    if _resolved(task.workspace_root) != str(root):
        errors.append("Plan belongs to a different workspace")
    if task.conversation_id and plan.conversation_id and plan.conversation_id != task.conversation_id:
        errors.append("Plan belongs to a different conversation")
    if task.session_id and plan.session_id and plan.session_id != task.session_id:
        errors.append("Plan belongs to a different ACP session")
    if not plan.steps:
        errors.append("Plan has no implementation steps")
    if len(plan.steps) > MAX_PLAN_STEPS:
        errors.append("Plan exceeds the maximum step count")
    step_ids = [step.step_id for step in plan.steps]
    if len(step_ids) != len(set(step_ids)):
        errors.append("Plan contains duplicate step IDs")
    orders = [step.order for step in plan.steps]
    if len(orders) != len(set(orders)):
        errors.append("Plan contains duplicate step ordering")
    known = set(step_ids)
    for step in plan.steps:
        for dep in step.dependencies:
            if dep not in known:
                errors.append(f"Step {step.step_id} depends on missing step {dep}")
    # Cycle detection.
    graph = {step.step_id: list(step.dependencies) for step in plan.steps}
    visiting: set[str] = set()
    visited: set[str] = set()

    def _visit(node: str) -> None:
        if node in visiting:
            errors.append("Plan dependency graph contains a cycle")
            return
        if node in visited:
            return
        visiting.add(node)
        for dep in graph.get(node, []):
            _visit(dep)
        visiting.remove(node)
        visited.add(node)

    for node in graph:
        _visit(node)
    inspected = _normalize_inspected(inspected_files)
    evidence_paths: list[str] = []
    for step in plan.steps:
        for evidence in step.evidence:
            if not _evidence_is_path_like(evidence):
                continue
            try:
                rel = _safe_relative(
                    root, _normalize_evidence_path(evidence), must_exist=True
                )
            except PlanValidationError as exc:
                errors.append(f"Step {step.step_id}: {exc}")
                continue
            evidence_paths.append(rel)
            if rel not in inspected and str((root / rel).resolve()) not in inspected:
                errors.append(
                    f"Step {step.step_id} cites an uninspected evidence file: {rel}"
                )
        for expected in step.expected_files:
            try:
                _safe_relative(root, expected)
            except PlanValidationError as exc:
                errors.append(f"Step {step.step_id}: {exc}")
    for path in plan.files_to_inspect:
        try:
            _safe_relative(root, path)
        except PlanValidationError as exc:
            errors.append(str(exc))
    changed: list[str] = []
    for path in plan.files_expected_changed:
        try:
            rel = _safe_relative(root, path, must_exist=True)
        except PlanValidationError as exc:
            errors.append(str(exc))
            continue
        if rel in changed:
            errors.append(f"Duplicate expected-changed file: {rel}")
        changed.append(rel)
    if len(changed) > max_files:
        errors.append(f"Plan exceeds the ChangeSet file limit ({max_files})")
    plan.files_expected_changed = changed
    if plan.unverified_assumptions and not isinstance(plan.unverified_assumptions, list):
        errors.append("Unverified assumptions must be a list")
    if errors:
        plan.validation_status = PlanValidationStatus.INVALID
        plan.validation_errors = errors
        raise PlanValidationError("; ".join(errors))
    plan.validation_status = PlanValidationStatus.VALID
    plan.validation_errors = []
    plan.updated_at = time.time()
    return plan


def validate_proposal_scope(
    plan: ImplementationPlan,
    *,
    task: CodingTask,
    proposal: Any,
    inspected_files: Iterable[str],
) -> ScopeValidationResult:
    """Deterministically bind a parsed proposal to the accepted plan scope."""
    errors: list[str] = []
    warnings: list[str] = []
    affected_steps: list[str] = []
    affected_files: list[str] = []
    stale_plan = False
    invalid_provenance = False
    stale_evidence = False
    out_of_scope = False
    requires_revision = False
    unsupported_operation = False
    if plan.task_id != task.task_id:
        invalid_provenance = True
        errors.append("Plan belongs to a different coding task")
    proposal_task_id = str(getattr(proposal, "task_id", "") or "")
    if not proposal_task_id or proposal_task_id != task.task_id:
        invalid_provenance = True
        errors.append("Proposal is missing or has a different coding task association")
    if _resolved(plan.workspace_root) != _resolved(task.workspace_root):
        invalid_provenance = True
        errors.append("Plan belongs to a different workspace")
    if plan.validation_status is not PlanValidationStatus.VALID:
        stale_plan = True
        errors.append("Accepted plan validation is no longer valid")
    if plan.user_decision is not PlanUserDecision.ACCEPTED or plan.decision_actor != "user":
        stale_plan = True
        errors.append("Plan is not explicitly accepted by the user")
    root = Path(plan.workspace_root).resolve()
    allowed_files = {
        _safe_relative(root, path)
        for path in plan.files_expected_changed
    }
    root_steps = {step.step_id: step for step in plan.steps}
    inspected = _normalize_inspected(inspected_files)
    files = list(getattr(proposal, "files", []) or [])
    if not files:
        errors.append("Proposal contains no file changes")
        return ScopeValidationResult(
            ScopeValidationOutcome.REJECTED,
            errors=errors,
            affected_steps=affected_steps,
            affected_files=affected_files,
        )
    proposed_paths: set[str] = set()
    for item in files:
        raw_path = str(getattr(item, "path", "") or "")
        try:
            rel = _safe_relative(root, raw_path)
        except PlanValidationError as exc:
            invalid_provenance = True
            errors.append(str(exc))
            continue
        affected_files.append(rel)
        proposed_paths.add(rel)
        operation = str(getattr(item, "operation", "replace") or "replace").strip().lower()
        if operation not in {"replace", "create", "delete"}:
            unsupported_operation = True
            errors.append(f"Unsupported operation for {rel}: {operation}")
        if rel not in allowed_files:
            out_of_scope = True
            if rel in {
                _safe_relative(root, path) for path in plan.files_to_inspect
            }:
                requires_revision = True
                errors.append(
                    f"File {rel} was inspected but is not authorized for change; plan revision required"
                )
            else:
                errors.append(f"Unplanned target file: {rel}")
        plan_id = str(getattr(item, "plan_id", "") or "")
        plan_revision = int(getattr(item, "plan_revision", 0) or 0)
        if not plan_id or not plan_revision:
            invalid_provenance = True
            errors.append(f"Proposal file {rel} is missing plan association")
        else:
            if plan_id != plan.plan_id:
                stale_plan = True
                errors.append(f"Proposal file {rel} references a different plan")
            if plan_revision != plan.revision:
                stale_plan = True
                errors.append(
                    f"Proposal file {rel} references a stale plan revision"
                )
        step_ids = [str(value) for value in getattr(item, "step_ids", [])]
        if not step_ids:
            out_of_scope = True
            errors.append(f"Proposal file {rel} has no implementation step mapping")
        for step_id in step_ids:
            affected_steps.append(step_id)
            if step_id not in root_steps:
                out_of_scope = True
                errors.append(
                    f"Proposal file {rel} references an unknown step: {step_id}"
                )
        if not str(getattr(item, "explanation", "") or "").strip():
            invalid_provenance = True
            errors.append(f"Proposal file {rel} has no change rationale")
        evidence = [str(value) for value in getattr(item, "evidence", [])]
        if not evidence:
            stale_evidence = True
            errors.append(f"Proposal file {rel} has no evidence reference")
        for raw_evidence in evidence:
            if not _evidence_is_path_like(raw_evidence):
                continue
            try:
                ev_rel = _safe_relative(
                    root, _normalize_evidence_path(raw_evidence), must_exist=True
                )
            except PlanValidationError as exc:
                stale_evidence = True
                errors.append(f"Proposal evidence for {rel}: {exc}")
                continue
            if ev_rel not in inspected:
                stale_evidence = True
                errors.append(
                    f"Proposal evidence is not from an inspected file: {ev_rel}"
                )
    missing_planned = sorted(allowed_files - proposed_paths)
    if missing_planned:
        warnings.append(
            "Accepted plan expects additional target files: " + ", ".join(missing_planned)
        )
    if plan.unverified_assumptions:
        warnings.append(
            "Plan contains declared unverified assumptions requiring review: "
            + "; ".join(plan.unverified_assumptions)
        )
    if stale_plan:
        outcome = ScopeValidationOutcome.STALE_PLAN
    elif invalid_provenance:
        outcome = ScopeValidationOutcome.INVALID_PROVENANCE
    elif unsupported_operation:
        outcome = ScopeValidationOutcome.UNSUPPORTED_OPERATION
    elif stale_evidence:
        outcome = ScopeValidationOutcome.STALE_EVIDENCE
    elif requires_revision:
        outcome = ScopeValidationOutcome.REQUIRES_PLAN_REVISION
    elif out_of_scope:
        outcome = ScopeValidationOutcome.OUT_OF_SCOPE
    elif warnings:
        outcome = ScopeValidationOutcome.VALID_WITH_WARNINGS
    else:
        outcome = ScopeValidationOutcome.VALID
    return ScopeValidationResult(
        outcome,
        errors=errors,
        warnings=warnings,
        affected_steps=sorted(set(affected_steps)),
        affected_files=sorted(set(affected_files)),
    )


class CodingPlanService:
    """Bounded plan registry and user-decision authority."""

    def __init__(
        self,
        *,
        max_plans: int = MAX_PLANS,
        workflow_store: Any | None = None,
    ) -> None:
        self._max_plans = max(10, int(max_plans))
        self._plans: dict[str, ImplementationPlan] = {}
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
            self.recovery_issues.append(f"Plan records could not be loaded: {load_error}")
            return
        try:
            section = store.get_workflow_section("coding_plans")
        except Exception as exc:
            self.recovery_issues.append(f"Plan records unavailable: {exc}")
            return
        if section is None:
            return
        items = section.get("plans") if isinstance(section, dict) else None
        if not isinstance(items, list):
            self.recovery_issues.append("Plan record section is malformed")
            return
        for index, raw in enumerate(items[: self._max_plans]):
            try:
                plan = ImplementationPlan.from_persisted_dict(raw)
            except Exception as exc:
                self.recovery_issues.append(f"Plan record #{index + 1} rejected: {exc}")
                continue
            if plan.decision_actor not in {"", "user"}:
                self.recovery_issues.append(
                    f"Plan {plan.plan_id} has an invalid decision actor and was rejected"
                )
                continue
            self._plans[plan.plan_id] = plan

    def _persist_locked(self) -> None:
        store = self._workflow_store
        if store is None:
            return
        payload = {
            "version": 1,
            "plans": [plan.to_safe_dict() for plan in self._plans.values()],
        }
        try:
            store.save_workflow_section("coding_plans", payload)
        except Exception as exc:
            raise PlanStateError(f"Plan state could not be persisted: {exc}") from exc

    def flush(self) -> None:
        with self._lock:
            self._persist_locked()

    def parse_plan_response(
        self,
        text: str,
        *,
        task: CodingTask,
        inspected_files: Iterable[str],
        max_files: int = 64,
    ) -> ImplementationPlan | None:
        payload = _extract_payload(text)
        if payload is None:
            return None
        if payload.get("version", PLAN_VERSION) != PLAN_VERSION:
            raise PlanFormatError(
                f"Unsupported implementation plan version: {payload.get('version')!r}"
            )
        payload_task_id = str(payload.get("task_id", "") or "").strip()
        if payload_task_id and payload_task_id != task.task_id:
            raise PlanValidationError("Plan belongs to a different coding task")
        plan = ImplementationPlan(
            plan_id=f"plan_{uuid.uuid4().hex[:12]}",
            task_id=task.task_id,
            workspace_root=_resolved(task.workspace_root),
            conversation_id=str(payload.get("conversation_id", "") or task.conversation_id),
            session_id=str(payload.get("session_id", "") or task.session_id),
            user_request_summary=_require_str(
                payload, "user_request_summary", allow_empty=True
            )
            or task.request_summary,
            title=_require_str(payload, "title"),
            objective=_require_str(payload, "objective"),
            steps=_payload_to_steps(payload),
            expected_outcome=str(payload.get("expected_outcome", "") or ""),
            validation_suggestions=_string_list(payload, "validation_suggestions"),
            files_to_inspect=_string_list(payload, "files_to_inspect"),
            files_expected_changed=_string_list(payload, "files_expected_changed"),
            unverified_assumptions=_string_list(payload, "unverified_assumptions"),
            revision=1,
        )
        validate_plan_against_workspace(
            plan, task=task, inspected_files=inspected_files, max_files=max_files
        )
        with self._lock:
            self._plans[plan.plan_id] = plan
            try:
                self._persist_locked()
            except Exception:
                self._plans.pop(plan.plan_id, None)
                raise
            self._prune_locked()
        return plan

    def parse_plan_revision_response(
        self,
        plan_id: str,
        text: str,
        *,
        task: CodingTask,
        inspected_files: Iterable[str],
        max_files: int = 64,
    ) -> ImplementationPlan | None:
        payload = _extract_payload(text)
        if payload is None:
            return None
        return self.create_revision(
            plan_id,
            task=task,
            payload=payload,
            inspected_files=inspected_files,
            max_files=max_files,
        )

    def validate_existing(
        self,
        plan: ImplementationPlan,
        *,
        task: CodingTask,
        inspected_files: Iterable[str],
        max_files: int = 64,
    ) -> ImplementationPlan:
        result = validate_plan_against_workspace(
            plan, task=task, inspected_files=inspected_files, max_files=max_files
        )
        with self._lock:
            self._persist_locked()
        return result

    def get(self, plan_id: str) -> ImplementationPlan | None:
        with self._lock:
            return self._plans.get(str(plan_id or ""))

    def current_for_task(self, task_id: str) -> ImplementationPlan | None:
        with self._lock:
            candidates = [p for p in self._plans.values() if p.task_id == task_id]
            return max(candidates, key=lambda p: p.revision) if candidates else None

    def accept_plan(
        self,
        plan_id: str,
        *,
        actor: str,
        revision: int | None = None,
        workspace_root: str | Path | None = None,
    ) -> ImplementationPlan:
        return self._decide(
            plan_id,
            actor=actor,
            decision=PlanUserDecision.ACCEPTED,
            revision=revision,
            workspace_root=workspace_root,
        )

    def reject_plan(
        self,
        plan_id: str,
        *,
        actor: str,
        revision: int | None = None,
        reason: str = "",
    ) -> ImplementationPlan:
        return self._decide(
            plan_id,
            actor=actor,
            decision=PlanUserDecision.REJECTED,
            revision=revision,
            reason=reason,
        )

    def request_revision(
        self,
        plan_id: str,
        *,
        actor: str,
        revision: int | None = None,
        note: str = "",
    ) -> ImplementationPlan:
        return self._decide(
            plan_id,
            actor=actor,
            decision=PlanUserDecision.REVISION_REQUESTED,
            revision=revision,
            reason=note,
        )

    def _decide(
        self,
        plan_id: str,
        *,
        actor: str,
        decision: PlanUserDecision,
        revision: int | None = None,
        workspace_root: str | Path | None = None,
        reason: str = "",
    ) -> ImplementationPlan:
        if actor != "user":
            raise PlanPermissionDenied("Only an explicit user action may decide a plan")
        with self._lock:
            plan = self._plans.get(str(plan_id or ""))
            if plan is None:
                raise PlanStateError(f"Unknown implementation plan: {plan_id}")
            if plan.validation_status is PlanValidationStatus.STALE:
                raise PlanStaleError("Implementation plan is stale after a workspace change")
            if plan.validation_status is not PlanValidationStatus.VALID:
                raise PlanStateError("Implementation plan must be valid before review")
            if revision is not None and int(revision) != plan.revision:
                raise PlanStaleError("Plan revision is no longer current")
            if workspace_root is not None and _resolved(workspace_root) != plan.workspace_root:
                raise PlanStaleError("Plan belongs to a different workspace")
            if decision is PlanUserDecision.ACCEPTED:
                if plan.user_decision is PlanUserDecision.ACCEPTED and plan.decision_actor == "user":
                    return plan
                if plan.user_decision is not PlanUserDecision.PENDING:
                    raise PlanStateError("Plan has already been decided")
            elif plan.user_decision is not PlanUserDecision.PENDING:
                if plan.user_decision is decision:
                    return plan
                if (
                    decision is PlanUserDecision.REVISION_REQUESTED
                    and plan.user_decision is PlanUserDecision.ACCEPTED
                ):
                    # A plan-drift revision request explicitly withdraws the
                    # previous user acceptance; the old revision remains auditable.
                    pass
                else:
                    raise PlanStateError("Plan has already been decided")
            if decision is not PlanUserDecision.ACCEPTED and not reason:
                reason = decision.value
            snapshot = plan.to_safe_dict()
            plan.user_decision = decision
            plan.decision_actor = actor
            plan.decision_at = time.time()
            plan.updated_at = plan.decision_at
            plan.validation_errors = [reason] if reason else []
            plan.revision_history.append(plan.revision)
            try:
                self._persist_locked()
            except Exception:
                restored = ImplementationPlan.from_persisted_dict(snapshot)
                plan.__dict__.update(restored.__dict__)
                raise
            return plan

    def create_revision(
        self,
        plan_id: str,
        *,
        task: CodingTask,
        payload: dict[str, Any],
        inspected_files: Iterable[str],
        max_files: int = 64,
    ) -> ImplementationPlan:
        if payload.get("type") != PLAN_TYPE:
            raise PlanFormatError("Revision payload is not a kali_implementation_plan")
        with self._lock:
            plan = self._plans.get(str(plan_id or ""))
            if plan is None:
                raise PlanStateError(f"Unknown implementation plan: {plan_id}")
            if plan.task_id != task.task_id:
                raise PlanValidationError("Revision belongs to a different task")
            plan.revision += 1
            plan.updated_at = time.time()
            plan.title = _require_str(payload, "title")
            plan.objective = _require_str(payload, "objective")
            plan.user_request_summary = (
                _require_str(payload, "user_request_summary", allow_empty=True)
                or task.request_summary
            )
            plan.steps = _payload_to_steps(payload)
            plan.expected_outcome = str(payload.get("expected_outcome", "") or "")
            plan.validation_suggestions = _string_list(payload, "validation_suggestions")
            plan.files_to_inspect = _string_list(payload, "files_to_inspect")
            plan.files_expected_changed = _string_list(payload, "files_expected_changed")
            plan.unverified_assumptions = _string_list(payload, "unverified_assumptions")
            plan.user_decision = PlanUserDecision.PENDING
            plan.decision_actor = ""
            plan.decision_at = 0.0
            plan.validation_status = PlanValidationStatus.PENDING
            plan.scope_status = ""
            plan.scope_warnings = []
            plan.scope_errors = []
            validate_plan_against_workspace(
                plan, task=task, inspected_files=inspected_files, max_files=max_files
            )
            self._persist_locked()
            return plan

    def invalidate_workspace_change(self, new_workspace_root: str | Path) -> int:
        new_root = _resolved(new_workspace_root)
        changed = 0
        with self._lock:
            for plan in self._plans.values():
                if (
                    plan.workspace_root != new_root
                    and plan.validation_status is PlanValidationStatus.VALID
                ):
                    plan.validation_status = PlanValidationStatus.STALE
                    plan.updated_at = time.time()
                    changed += 1
            if changed:
                self._persist_locked()
        return changed

    def proposal_allowed(self, plan: ImplementationPlan, *, task: CodingTask) -> bool:
        return (
            plan.task_id == task.task_id
            and plan.workspace_root == _resolved(task.workspace_root)
            and plan.validation_status is PlanValidationStatus.VALID
            and plan.user_decision is PlanUserDecision.ACCEPTED
            and plan.decision_actor == "user"
        )

    def set_step_status(
        self,
        plan_id: str,
        step_id: str,
        status: PlanStepStatus | str,
        *,
        reason: str = "",
    ) -> PlanStep:
        from aura.core.coding_tasks import CodingTaskState  # noqa: F401

        target = PlanStepStatus(status)
        transitions = {
            PlanStepStatus.PENDING: {
                PlanStepStatus.INSPECTING,
                PlanStepStatus.READY_FOR_PROPOSAL,
                PlanStepStatus.PROPOSAL_GENERATED,
                PlanStepStatus.WAITING_FOR_REVIEW,
                PlanStepStatus.REJECTED,
                PlanStepStatus.BLOCKED,
                PlanStepStatus.REQUIRES_REVISION,
                PlanStepStatus.CANCELLED,
            },
            PlanStepStatus.INSPECTING: {
                PlanStepStatus.READY_FOR_PROPOSAL,
                PlanStepStatus.BLOCKED,
                PlanStepStatus.REQUIRES_REVISION,
                PlanStepStatus.CANCELLED,
            },
            PlanStepStatus.READY_FOR_PROPOSAL: {
                PlanStepStatus.PROPOSAL_GENERATED,
                PlanStepStatus.WAITING_FOR_REVIEW,
                PlanStepStatus.BLOCKED,
                PlanStepStatus.CANCELLED,
            },
            PlanStepStatus.PLANNED: {
                PlanStepStatus.INSPECTING,
                PlanStepStatus.READY_FOR_PROPOSAL,
                PlanStepStatus.REQUIRES_REVISION,
                PlanStepStatus.CANCELLED,
            },
            PlanStepStatus.PROPOSAL_GENERATED: {
                PlanStepStatus.WAITING_FOR_REVIEW,
                PlanStepStatus.REJECTED,
                PlanStepStatus.FAILED,
                PlanStepStatus.CANCELLED,
            },
            PlanStepStatus.WAITING_FOR_REVIEW: {
                PlanStepStatus.APPROVED,
                PlanStepStatus.REJECTED,
                PlanStepStatus.FAILED,
                PlanStepStatus.REQUIRES_REVISION,
                PlanStepStatus.CANCELLED,
            },
            PlanStepStatus.APPROVED: {
                PlanStepStatus.APPLIED,
                PlanStepStatus.FAILED,
                PlanStepStatus.REQUIRES_REVISION,
                PlanStepStatus.CANCELLED,
            },
            PlanStepStatus.APPLIED: {
                PlanStepStatus.VERIFIED,
                PlanStepStatus.FAILED,
                PlanStepStatus.REQUIRES_REVISION,
                PlanStepStatus.PENDING,
            },
            PlanStepStatus.VERIFIED: {
                PlanStepStatus.REQUIRES_REVISION,
                PlanStepStatus.PENDING,
            },
            PlanStepStatus.REJECTED: {PlanStepStatus.REQUIRES_REVISION},
            PlanStepStatus.REQUIRES_REVISION: {PlanStepStatus.PENDING},
            PlanStepStatus.BLOCKED: {PlanStepStatus.PENDING, PlanStepStatus.CANCELLED},
            PlanStepStatus.FAILED: {PlanStepStatus.REQUIRES_REVISION, PlanStepStatus.CANCELLED},
            PlanStepStatus.CANCELLED: set(),
            PlanStepStatus.IN_PROGRESS: {
                PlanStepStatus.PROPOSAL_GENERATED,
                PlanStepStatus.WAITING_FOR_REVIEW,
                PlanStepStatus.BLOCKED,
                PlanStepStatus.CANCELLED,
            },
            PlanStepStatus.COMPLETED: set(),
            PlanStepStatus.SKIPPED: set(),
        }
        with self._lock:
            plan = self._plans.get(str(plan_id or ""))
            if plan is None:
                raise PlanStateError(f"Unknown implementation plan: {plan_id}")
            step = next((s for s in plan.steps if s.step_id == step_id), None)
            if step is None:
                raise PlanStateError(f"Unknown plan step: {step_id}")
            if step.status is target:
                return step
            if target not in transitions.get(step.status, set()):
                raise PlanStateError(
                    f"Cannot move step {step_id} from {step.status.value} to {target.value}"
                )
            if target in {
                PlanStepStatus.APPLIED,
                PlanStepStatus.VERIFIED,
                PlanStepStatus.COMPLETED,
            }:
                by_id = {s.step_id: s for s in plan.steps}
                for dep_id in step.dependencies:
                    dep = by_id.get(dep_id)
                    if dep is None or dep.status not in {
                        PlanStepStatus.APPLIED,
                        PlanStepStatus.VERIFIED,
                        PlanStepStatus.COMPLETED,
                    }:
                        raise PlanStateError(
                            f"Step {step_id} dependency {dep_id} is not applied or verified"
                        )
            step.status = target
            plan.updated_at = time.time()
            if reason:
                plan.validation_errors = [reason]
            self._persist_locked()
            return step

    def sync_steps_from_change_set(self, change_set: Any) -> int:
        state_value = str(
            getattr(
                getattr(change_set, "state", ""),
                "value",
                getattr(change_set, "state", ""),
            )
        )
        status_map = {
            "ready_for_review": PlanStepStatus.WAITING_FOR_REVIEW,
            "reviewed": PlanStepStatus.WAITING_FOR_REVIEW,
            "approved": PlanStepStatus.APPROVED,
            "applied": PlanStepStatus.APPLIED,
            "verified": PlanStepStatus.VERIFIED,
            "rolled_back": PlanStepStatus.PENDING,
            "rejected": PlanStepStatus.REJECTED,
            "failed": PlanStepStatus.FAILED,
            "partial_failure": PlanStepStatus.FAILED,
            "manual_recovery_required": PlanStepStatus.FAILED,
            "invalidated": PlanStepStatus.REQUIRES_REVISION,
            "expired": PlanStepStatus.REQUIRES_REVISION,
        }
        target = status_map.get(state_value)
        if target is None:
            return 0
        changed = 0
        workspace = _resolved(getattr(change_set, "workspace_root", "") or "")
        for item in list(getattr(change_set, "files", []) or []):
            plan_id = str(getattr(item, "plan_id", "") or "")
            if not plan_id:
                continue
            plan_revision = int(getattr(item, "plan_revision", 0) or 0)
            plan = self.get(plan_id)
            if plan is None:
                continue
            if plan_revision and plan_revision != plan.revision:
                continue
            if workspace and workspace != plan.workspace_root:
                continue
            for step_id in list(getattr(item, "step_ids", []) or []):
                try:
                    before = next(
                        s.status for s in plan.steps if s.step_id == step_id
                    )
                    self.set_step_status(plan_id, step_id, target)
                    if before is not target:
                        changed += 1
                except PlanStateError:
                    continue
        if changed:
            with self._lock:
                self._persist_locked()
        return changed

    def _prune_locked(self) -> None:
        if len(self._plans) <= self._max_plans:
            return
        removable = sorted(
            (
                p
                for p in self._plans.values()
                if p.user_decision is not PlanUserDecision.PENDING
            ),
            key=lambda p: p.updated_at,
        )
        for plan in removable[: len(self._plans) - self._max_plans]:
            self._plans.pop(plan.plan_id, None)
