"""Stage 06.5.2 structured implementation-plan validation and orchestration."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.core.coding_plans import (
    CodingPlanService,
    PlanFormatError,
    PlanPermissionDenied,
    PlanStaleError,
    PlanStateError,
    PlanUserDecision,
    PlanValidationError,
)
from aura.core.coding_tasks import CodingTaskService, CodingTaskState


def _setup(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (root / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    tasks = CodingTaskService()
    task = tasks.create_task(
        task_id="task-plan-1",
        workspace_root=root,
        conversation_id="conv-1",
        session_id="sess-1",
        title="Update service",
        request_summary="Return two from the service",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    tasks.transition(task.task_id, CodingTaskState.PLANNING)
    plans = CodingPlanService()
    return root, tasks, task, plans


def _payload(root: Path, **overrides) -> dict:
    payload = {
        "type": "kali_implementation_plan",
        "version": 1,
        "task_id": "task-plan-1",
        "title": "Implement service update",
        "objective": "Update service behavior safely",
        "user_request_summary": "Return two from the service",
        "expected_outcome": "Service returns two and tests pass",
        "validation_suggestions": ["Run targeted tests"],
        "files_to_inspect": ["service.py", "models.py"],
        "files_expected_changed": ["service.py"],
        "unverified_assumptions": ["No hidden callers rely on return one"],
        "steps": [
            {
                "step_id": "step-1",
                "order": 1,
                "description": "Inspect service implementation",
                "rationale": "Confirm the current return value",
                "dependencies": [],
                "evidence": ["service.py"],
                "expected_files": ["service.py"],
                "validation_criteria": ["Current behavior is understood"],
            },
            {
                "step_id": "step-2",
                "order": 2,
                "description": "Change the return value to two",
                "rationale": "Implement the requested behavior",
                "dependencies": ["step-1"],
                "evidence": ["service.py"],
                "expected_files": ["service.py"],
                "validation_criteria": ["Targeted tests pass"],
            },
        ],
    }
    payload.update(overrides)
    return payload


def _fence(payload: dict) -> str:
    return "Plan follows.\n\n```kali-implementation-plan\n" + json.dumps(payload) + "\n```"


def test_plan_creation_stable_identity_and_task_workspace_association(
    tmp_path: Path,
) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    plan = plans.parse_plan_response(
        _fence(_payload(root)),
        task=task,
        inspected_files=["service.py", "models.py"],
    )
    assert plan is not None
    assert plan.plan_id.startswith("plan_")
    assert plan.task_id == task.task_id
    assert plan.workspace_root == str(root.resolve())
    assert plan.revision == 1
    assert plan.validation_status.value == "valid"
    assert [step.step_id for step in plan.steps] == ["step-1", "step-2"]
    assert plan.files_expected_changed == ["service.py"]
    assert plan.unverified_assumptions
    assert plans.get(plan.plan_id) is plan
    assert plans.current_for_task(task.task_id) is plan


def test_plan_schema_and_format_rejections(tmp_path: Path) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    with pytest.raises(PlanFormatError):
        plans.parse_plan_response(
            _fence(_payload(root, version=2)),
            task=task,
            inspected_files=["service.py"],
        )
    assert (
        plans.parse_plan_response(
            "ordinary assistant prose with no plan", task=task, inspected_files=[]
        )
        is None
    )
    with pytest.raises(PlanFormatError):
        plans.parse_plan_response(
            "```kali-implementation-plan\n{not-json}\n```",
            task=task,
            inspected_files=["service.py"],
        )


def test_plan_duplicate_steps_missing_dependencies_cycles_and_invalid_paths(
    tmp_path: Path,
) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    duplicate = _payload(root)
    duplicate["steps"][1]["step_id"] = "step-1"
    with pytest.raises(PlanValidationError, match="duplicate step IDs"):
        plans.parse_plan_response(
            _fence(duplicate), task=task, inspected_files=["service.py"]
        )
    missing = _payload(root)
    missing["steps"][1]["dependencies"] = ["missing-step"]
    with pytest.raises(PlanValidationError, match="missing step"):
        plans.parse_plan_response(
            _fence(missing), task=task, inspected_files=["service.py"]
        )
    cyclic = _payload(root)
    cyclic["steps"][0]["dependencies"] = ["step-2"]
    with pytest.raises(PlanValidationError, match="cycle"):
        plans.parse_plan_response(
            _fence(cyclic), task=task, inspected_files=["service.py"]
        )
    traversal = _payload(root)
    traversal["files_expected_changed"] = ["../outside.py"]
    with pytest.raises(PlanValidationError, match="outside"):
        plans.parse_plan_response(
            _fence(traversal), task=task, inspected_files=["service.py"]
        )


def test_plan_evidence_must_be_actual_inspected_workspace_file(
    tmp_path: Path,
) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    with pytest.raises(PlanValidationError, match="uninspected"):
        plans.parse_plan_response(
            _fence(_payload(root)),
            task=task,
            inspected_files=["models.py"],
        )
    missing = _payload(root)
    missing["steps"][0]["evidence"] = ["missing.py"]
    with pytest.raises(PlanValidationError, match="does not exist"):
        plans.parse_plan_response(
            _fence(missing), task=task, inspected_files=["service.py", "missing.py"]
        )


def test_plan_revision_invalidates_previous_acceptance_and_stale_revision(
    tmp_path: Path,
) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    plan = plans.parse_plan_response(
        _fence(_payload(root)),
        task=task,
        inspected_files=["service.py"],
    )
    assert plan is not None
    assert (
        plans.accept_plan(
            plan.plan_id,
            actor="user",
            revision=1,
            workspace_root=root,
        ).user_decision
        is PlanUserDecision.ACCEPTED
    )
    with pytest.raises(PlanPermissionDenied):
        plans.accept_plan(plan.plan_id, actor="model", revision=1)
    with pytest.raises(PlanStaleError):
        plans.accept_plan(plan.plan_id, actor="user", revision=2)
    revised_payload = _payload(root, title="Revised plan")
    revised = plans.create_revision(
        plan.plan_id,
        task=task,
        payload=revised_payload,
        inspected_files=["service.py"],
    )
    assert revised.revision == 2
    assert revised.user_decision is PlanUserDecision.PENDING
    assert revised.decision_actor == ""
    with pytest.raises(PlanStaleError):
        plans.accept_plan(plan.plan_id, actor="user", revision=1)
    accepted = plans.accept_plan(
        plan.plan_id, actor="user", revision=2, workspace_root=root
    )
    assert accepted.user_decision is PlanUserDecision.ACCEPTED
    assert plans.proposal_allowed(accepted, task=task) is True


def test_plan_reject_revision_request_cancel_and_workspace_staleness(
    tmp_path: Path,
) -> None:
    root, tasks, task, plans = _setup(tmp_path)
    plan = plans.parse_plan_response(
        _fence(_payload(root)),
        task=task,
        inspected_files=["service.py"],
    )
    assert plan is not None
    rejected = plans.reject_plan(
        plan.plan_id, actor="user", revision=1, reason="not desired"
    )
    assert rejected.user_decision is PlanUserDecision.REJECTED
    assert plans.proposal_allowed(rejected, task=task) is False
    with pytest.raises(PlanStateError):
        plans.accept_plan(plan.plan_id, actor="user", revision=1)

    plan2 = plans.parse_plan_response(
        _fence(_payload(root, task_id=task.task_id)),
        task=task,
        inspected_files=["service.py"],
    )
    assert plan2 is not None
    requested = plans.request_revision(
        plan2.plan_id, actor="user", revision=1, note="please simplify"
    )
    assert requested.user_decision is PlanUserDecision.REVISION_REQUESTED
    other = tmp_path / "other"
    other.mkdir()
    assert plans.invalidate_workspace_change(other) >= 1
    with pytest.raises(PlanStaleError):
        plans.request_revision(plan2.plan_id, actor="user", revision=1)
    tasks.cancel(task.task_id, "cancelled during plan generation")
    assert task.state is CodingTaskState.CANCELLED


def test_bare_json_plan_envelope_is_accepted_without_a_fence(tmp_path: Path) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    bare = json.dumps(_payload(root))
    assert bare.startswith("{")
    plan = plans.parse_plan_response(
        bare, task=task, inspected_files=["service.py", "models.py"]
    )
    assert plan is not None
    assert plan.validation_status.value == "valid"
    assert [step.step_id for step in plan.steps] == ["step-1", "step-2"]


def test_bare_json_without_plan_marker_is_still_rejected(tmp_path: Path) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    payload = _payload(root)
    payload["type"] = "some_other_payload"
    assert (
        plans.parse_plan_response(
            json.dumps(payload), task=task, inspected_files=["service.py"]
        )
        is None
    )


def test_plan_parser_accepts_labeled_plain_fence(tmp_path: Path) -> None:
    from aura.core.coding_plans import _extract_payload

    root, _tasks, _task, _plans = _setup(tmp_path)
    payload = _payload(root)
    text = "```\nkali-implementation-plan: " + json.dumps(payload) + "\n```"
    parsed = _extract_payload(text)
    assert parsed is not None
    assert parsed["type"] == "kali_implementation_plan"


def test_plan_evidence_line_annotations_are_normalized(tmp_path: Path) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    payload = _payload(root)
    payload["steps"][0]["evidence"] = ["service.py line 2"]
    payload["steps"][1]["evidence"] = ["service.py:2"]
    plan = plans.parse_plan_response(
        _fence(payload),
        task=task,
        inspected_files=["service.py"],
    )
    assert plan is not None
    assert plan.steps[0].evidence == ["service.py line 2"]


def test_plan_non_path_evidence_entries_are_ignored(tmp_path: Path) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    payload = _payload(root)
    payload["steps"][1]["evidence"] = ["service.py", "pytest output indicating pass"]
    plan = plans.parse_plan_response(
        _fence(payload),
        task=task,
        inspected_files=["service.py"],
    )
    assert plan is not None
    assert "pytest output indicating pass" in plan.steps[1].evidence


def test_plan_fence_tolerates_trailing_prose_after_json(tmp_path: Path) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    payload = _payload(root)
    text = "```json\n" + json.dumps(payload) + "\n```\nHope this plan helps!"
    plan = plans.parse_plan_response(text, task=task, inspected_files=["service.py"])
    assert plan is not None
    assert plan.steps[0].evidence


def test_plan_fence_tolerates_truncated_json_prefix(tmp_path: Path) -> None:
    root, _tasks, task, plans = _setup(tmp_path)
    payload = _payload(root)
    body = json.dumps(payload)
    marker = '"Targeted tests pass"'
    cut = body.rfind(marker) + len('"Targeted tests')
    truncated = body[:cut]
    text = "```json\n" + truncated + "\n```"
    plan = plans.parse_plan_response(text, task=task, inspected_files=["service.py"])
    assert plan is not None
    assert plan.plan_id
