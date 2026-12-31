"""Stage 06.5.3 accepted-plan scope validation, drift workflow and step tracking."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.coding_plans import (
    CodingPlanService,
    PlanPermissionDenied,
    PlanStateError,
    PlanStepStatus,
    PlanUserDecision,
    ScopeValidationOutcome,
    validate_proposal_scope,
)
from aura.core.coding_tasks import CodingTaskService, CodingTaskState
from aura.core.kilo_change_proposals import (
    ChangeProposalFormatError,
    parse_proposal_response,
)
from aura.services.agent_coordinator import AgentCoordinator


def _setup(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (root / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "other.py").write_text("OTHER = 1\n", encoding="utf-8")
    tasks = CodingTaskService()
    task = tasks.create_task(
        task_id="task-scope-1",
        workspace_root=root,
        conversation_id="conv-1",
        session_id="sess-1",
        title="Update service",
        request_summary="Return two from service",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    tasks.transition(task.task_id, CodingTaskState.PLANNING)
    plans = CodingPlanService()
    return root, tasks, task, plans


def _plan_payload(root: Path, **overrides) -> dict:
    payload = {
        "type": "kali_implementation_plan",
        "version": 1,
        "task_id": "task-scope-1",
        "title": "Service update",
        "objective": "Return two",
        "user_request_summary": "Return two",
        "expected_outcome": "Service returns two",
        "validation_suggestions": ["Run tests"],
        "files_to_inspect": ["service.py", "models.py"],
        "files_expected_changed": ["service.py", "models.py"],
        "unverified_assumptions": [],
        "steps": [
            {
                "step_id": "step-1",
                "order": 1,
                "description": "Change service",
                "rationale": "Requested behavior",
                "dependencies": [],
                "evidence": ["service.py"],
                "expected_files": ["service.py"],
                "validation_criteria": ["Tests pass"],
            },
            {
                "step_id": "step-2",
                "order": 2,
                "description": "Update model constant",
                "rationale": "Keep model aligned",
                "dependencies": ["step-1"],
                "evidence": ["models.py"],
                "expected_files": ["models.py"],
                "validation_criteria": ["Tests pass"],
            },
        ],
    }
    payload.update(overrides)
    return payload


def _plan_text(payload: dict) -> str:
    return "```kali-implementation-plan\n" + json.dumps(payload) + "\n```"


def _accepted_plan(root: Path, tasks: CodingTaskService, task, plans, **overrides):
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload(root, **overrides)),
        task=task,
        inspected_files=["service.py", "models.py"],
    )
    assert plan is not None
    task = tasks.link_plan(
        task.task_id, plan.plan_id, plan.revision, workspace_root=root
    )
    assert plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    task = tasks.sync_from_plan(plan)
    return plan, task


def _proposal_text(
    plan,
    *,
    path: str = "service.py",
    content: str = "def run():\n    return 2\n",
    task_id: str = "task-scope-1",
    step_ids=None,
    evidence=None,
    plan_id: str | None = None,
    plan_revision: int | None = None,
    explanation: str = "Return two",
) -> str:
    item = {
        "path": path,
        "operation": "replace",
        "explanation": explanation,
        "proposed_content": content,
        "plan_id": plan.plan_id if plan_id is None else plan_id,
        "plan_revision": plan.revision if plan_revision is None else plan_revision,
        "step_ids": ["step-1"] if step_ids is None else step_ids,
        "evidence": [path] if evidence is None else evidence,
    }
    payload = {
        "type": "kali_change_proposal",
        "version": 1,
        "summary": "Update service",
        "rationale": "Implement accepted plan",
        "task_id": task_id,
        "files": [item],
    }
    return "```kali-change-proposal\n" + json.dumps(payload) + "\n```"


def _validate(root, plan, task, text):
    proposal = parse_proposal_response(text, root)
    assert proposal is not None
    return validate_proposal_scope(
        plan,
        task=task,
        proposal=proposal,
        inspected_files=["service.py", "models.py"],
    )


def test_valid_scope_and_warnings_are_deterministic(tmp_path: Path) -> None:
    root, tasks, task, plans = _setup(tmp_path)
    plan, task = _accepted_plan(
        root, tasks, task, plans, files_expected_changed=["service.py"]
    )
    text = _proposal_text(plan)
    valid = _validate(root, plan, task, text)
    assert valid.allowed is True
    assert valid.outcome is ScopeValidationOutcome.VALID
    assert valid.affected_steps == ["step-1"]
    assert valid.affected_files == ["service.py"]
    plan.unverified_assumptions = ["Behavior of callers unknown"]
    warned = _validate(root, plan, task, text)
    assert warned.outcome is ScopeValidationOutcome.VALID_WITH_WARNINGS
    assert warned.allowed is True
    assert warned.warnings


def test_scope_validation_outcomes_are_distinct_and_specific(tmp_path: Path) -> None:
    assert len({item.value for item in ScopeValidationOutcome}) == 9
    root, tasks, task, plans = _setup(tmp_path)
    plan, task = _accepted_plan(root, tasks, task, plans)
    stale = _validate(root, plan, task, _proposal_text(plan, plan_revision=99))
    assert stale.outcome is ScopeValidationOutcome.STALE_PLAN
    assert stale.allowed is False
    invalid = _validate(root, plan, task, _proposal_text(plan, task_id="task-other"))
    assert invalid.outcome is ScopeValidationOutcome.INVALID_PROVENANCE
    out = _validate(
        root,
        plan,
        task,
        _proposal_text(
            plan,
            path="other.py",
            content="OTHER = 2\n",
            evidence=["service.py"],
        ),
    )
    assert out.outcome is ScopeValidationOutcome.OUT_OF_SCOPE
    plan.files_expected_changed = ["service.py"]
    revision = _validate(
        root,
        plan,
        task,
        _proposal_text(
            plan,
            path="models.py",
            content="VALUE = 2\n",
            evidence=["models.py"],
        ),
    )
    assert revision.outcome is ScopeValidationOutcome.REQUIRES_PLAN_REVISION
    assert revision.allowed is False
    ev = _validate(root, plan, task, _proposal_text(plan, evidence=["missing.py"]))
    assert ev.outcome is ScopeValidationOutcome.STALE_EVIDENCE
    unsupported_proposal = parse_proposal_response(_proposal_text(plan), root)
    unsupported_proposal.files[0].operation = "rename"
    unsupported = validate_proposal_scope(
        plan,
        task=task,
        proposal=unsupported_proposal,
        inspected_files=["service.py", "models.py"],
    )
    assert unsupported.outcome is ScopeValidationOutcome.UNSUPPORTED_OPERATION
    create_proposal = parse_proposal_response(_proposal_text(plan), root)
    create_proposal.files[0].operation = "create"
    create_outcome = validate_proposal_scope(
        plan,
        task=task,
        proposal=create_proposal,
        inspected_files=["service.py", "models.py"],
    )
    assert create_outcome.outcome is not ScopeValidationOutcome.UNSUPPORTED_OPERATION
    step = _validate(root, plan, task, _proposal_text(plan, step_ids=["step-9"]))
    assert step.outcome is ScopeValidationOutcome.OUT_OF_SCOPE
    plan.user_decision = PlanUserDecision.PENDING
    plan.decision_actor = ""
    not_accepted = _validate(root, plan, task, _proposal_text(plan))
    assert not_accepted.outcome is ScopeValidationOutcome.STALE_PLAN


def test_unaccepted_and_empty_proposals_are_rejected(tmp_path: Path) -> None:
    root, tasks, task, plans = _setup(tmp_path)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload(root)),
        task=task,
        inspected_files=["service.py", "models.py"],
    )
    proposal = parse_proposal_response(_proposal_text(plan), root)
    result = validate_proposal_scope(
        plan, task=task, proposal=proposal, inspected_files=["service.py"]
    )
    assert result.outcome is ScopeValidationOutcome.STALE_PLAN
    assert result.allowed is False

    class Empty:
        task_id = task.task_id
        files = []

    empty = validate_proposal_scope(
        plan, task=task, proposal=Empty(), inspected_files=["service.py"]
    )
    assert empty.allowed is False
    assert empty.errors


def test_plan_drift_revision_workflow_preserves_old_changeset_and_rejects_old_plan(
    tmp_path: Path,
) -> None:
    root, tasks, task, plans = _setup(tmp_path)
    plan, task = _accepted_plan(
        root, tasks, task, plans, files_expected_changed=["service.py"]
    )
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    proposal = parse_proposal_response(_proposal_text(plan), root)
    assert proposal is not None
    old_change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task.task_id
    )
    requested = plans.request_revision(
        plan.plan_id, actor="user", revision=1, note="proposal requires drift review"
    )
    assert requested.user_decision is PlanUserDecision.REVISION_REQUESTED
    assert plans.proposal_allowed(plan, task=task) is False
    assert change_sets.get(old_change_set.change_set_id) is old_change_set
    old_scope = validate_proposal_scope(
        plan,
        task=task,
        proposal=proposal,
        inspected_files=["service.py", "models.py"],
    )
    assert old_scope.outcome is ScopeValidationOutcome.STALE_PLAN
    revision_payload = _plan_payload(root)
    revision_payload["steps"][0]["description"] = "Change service in a safer way"
    revised = plans.parse_plan_revision_response(
        plan.plan_id,
        _plan_text(revision_payload),
        task=task,
        inspected_files=["service.py", "models.py"],
    )
    assert revised is not None
    assert revised.revision == 2
    assert revised.user_decision is PlanUserDecision.PENDING
    with pytest.raises(PlanPermissionDenied):
        plans.accept_plan(plan.plan_id, actor="model", revision=2)
    accepted = plans.accept_plan(plan.plan_id, actor="user", revision=2, workspace_root=root)
    assert accepted.user_decision is PlanUserDecision.ACCEPTED
    stale = validate_proposal_scope(
        accepted,
        task=task,
        proposal=proposal,
        inspected_files=["service.py", "models.py"],
    )
    assert stale.outcome is ScopeValidationOutcome.STALE_PLAN
    assert stale.allowed is False
    assert 1 in accepted.revision_history
    fresh = _validate(root, accepted, task, _proposal_text(accepted))
    assert fresh.outcome is ScopeValidationOutcome.VALID_WITH_WARNINGS
    assert fresh.allowed is True


def test_changeset_plan_guard_blocks_old_revision_application(tmp_path: Path) -> None:
    root, tasks, task, plans = _setup(tmp_path)
    plan, task = _accepted_plan(root, tasks, task, plans)
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)

    def validate_scope(cs):
        for item in cs.files:
            if not getattr(item, "plan_id", ""):
                continue
            bound = plans.get(item.plan_id)
            if (
                bound is None
                or item.plan_revision != bound.revision
                or bound.user_decision.value != "accepted"
                or bound.decision_actor != "user"
            ):
                return False, "Implementation plan acceptance is no longer valid"
        return True, ""

    change_sets.plan_scope_validator = validate_scope
    proposal = parse_proposal_response(_proposal_text(plan), root)
    change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task.task_id
    )
    ok, reason = change_sets.validate_current(change_set.change_set_id)
    assert ok is True, reason
    plans.request_revision(plan.plan_id, actor="user", revision=1, note="drift")
    ok, reason = change_sets.validate_current(change_set.change_set_id)
    assert ok is False
    assert "plan" in reason.lower()
    assert change_sets.get(change_set.change_set_id).state.value == "invalidated"


def test_step_tracking_dependencies_duplicate_events_and_rollback(tmp_path: Path) -> None:
    root, tasks, task, plans = _setup(tmp_path)
    plan, task = _accepted_plan(root, tasks, task, plans)
    assert all(step.status is PlanStepStatus.PENDING for step in plan.steps)
    with pytest.raises(PlanStateError):
        plans.set_step_status(plan.plan_id, "step-1", PlanStepStatus.APPLIED)
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    proposal = parse_proposal_response(_proposal_text(plan), root)
    change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task.task_id
    )
    assert plans.sync_steps_from_change_set(change_set) == 1
    step1 = next(s for s in plan.steps if s.step_id == "step-1")
    assert step1.status is PlanStepStatus.WAITING_FOR_REVIEW
    assert plans.sync_steps_from_change_set(change_set) == 0
    plans.set_step_status(plan.plan_id, "step-1", PlanStepStatus.APPROVED)
    with pytest.raises(PlanStateError):
        plans.set_step_status(plan.plan_id, "step-2", PlanStepStatus.APPROVED)
    plans.set_step_status(plan.plan_id, "step-1", PlanStepStatus.APPLIED)
    plans.set_step_status(plan.plan_id, "step-2", PlanStepStatus.WAITING_FOR_REVIEW)
    plans.set_step_status(plan.plan_id, "step-2", PlanStepStatus.APPROVED)
    plans.set_step_status(plan.plan_id, "step-1", PlanStepStatus.PENDING)
    with pytest.raises(PlanStateError):
        plans.set_step_status(plan.plan_id, "step-2", PlanStepStatus.APPLIED)
    plans.set_step_status(plan.plan_id, "step-1", PlanStepStatus.WAITING_FOR_REVIEW)
    plans.set_step_status(plan.plan_id, "step-1", PlanStepStatus.APPROVED)
    plans.set_step_status(plan.plan_id, "step-1", PlanStepStatus.APPLIED)
    plans.set_step_status(plan.plan_id, "step-2", PlanStepStatus.APPLIED)
    state_type = change_set.state.__class__
    change_set.state = state_type("rolled_back")
    plans.sync_steps_from_change_set(change_set)
    assert (
        next(s for s in plan.steps if s.step_id == "step-1").status
        is PlanStepStatus.PENDING
    )
    for state_name in ("ready_for_review", "approved", "applied", "verified"):
        change_set.state = state_type(state_name)
        plans.sync_steps_from_change_set(change_set)
    assert plans.sync_steps_from_change_set(change_set) >= 0
    assert (
        next(s for s in plan.steps if s.step_id == "step-1").status
        is PlanStepStatus.VERIFIED
    )
    assert plans.sync_steps_from_change_set(change_set) == 0
    tasks.cancel(task.task_id, "user cancelled")
    assert task.state is CodingTaskState.CANCELLED


def test_multi_step_independent_proposals_keep_independent_state(tmp_path: Path) -> None:
    root, tasks, task, plans = _setup(tmp_path)
    plan, task = _accepted_plan(root, tasks, task, plans)
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    step1_text = _proposal_text(plan, step_ids=["step-1"])
    step2_text = _proposal_text(
        plan,
        path="models.py",
        content="VALUE = 2\n",
        step_ids=["step-2"],
        evidence=["models.py"],
    )
    first = parse_proposal_response(step1_text, root)
    second = parse_proposal_response(step2_text, root)
    assert first is not None and second is not None
    cs1 = change_sets.create_change_set(
        root, first.to_change_set_entries(), task_id=task.task_id
    )
    cs2 = change_sets.create_change_set(
        root, second.to_change_set_entries(), task_id=task.task_id
    )
    assert cs1.change_set_id != cs2.change_set_id
    assert cs1.files[0].plan_revision == cs2.files[0].plan_revision == plan.revision
    assert cs1.files[0].step_ids == ["step-1"]
    assert cs2.files[0].step_ids == ["step-2"]
    plans.sync_steps_from_change_set(cs1)
    plans.sync_steps_from_change_set(cs2)
    assert (
        next(s for s in plan.steps if s.step_id == "step-1").status
        is PlanStepStatus.WAITING_FOR_REVIEW
    )
    assert (
        next(s for s in plan.steps if s.step_id == "step-2").status
        is PlanStepStatus.WAITING_FOR_REVIEW
    )
    assert all(
        s.status not in {PlanStepStatus.APPLIED, PlanStepStatus.VERIFIED}
        for s in plan.steps
    )


def test_unsupported_operations_are_rejected_at_parse(tmp_path: Path) -> None:
    root, tasks, task, plans = _setup(tmp_path)
    plan, task = _accepted_plan(root, tasks, task, plans)
    payload = json.loads(_proposal_text(plan).split("```")[1].split("\n", 1)[1])
    payload["files"][0]["operation"] = "rename"
    with pytest.raises(ChangeProposalFormatError):
        parse_proposal_response(
            "```kali-change-proposal\n" + json.dumps(payload) + "\n```", root
        )
