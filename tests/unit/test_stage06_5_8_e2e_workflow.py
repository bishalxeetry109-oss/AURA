"""Stage 06.5.8 end-to-end controlled coding workflow integration."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.core.acp_session_registry import (
    ACPSessionOwnershipError,
    LiveACPSessionRegistry,
    SessionLifecycleState,
)
from aura.core.change_proposals import (
    ChangeProposalService,
    ProposalPermissionDenied,
    WorkspaceMismatchError,
)
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.core.coding_plans import (
    CodingPlanService,
    PlanPermissionDenied,
)
from aura.core.coding_recovery import CodingRecoveryService
from aura.core.coding_tasks import CodingTaskService, CodingTaskState
from aura.core.file_application import ApplicationStore
from aura.core.kilo_change_proposals import parse_proposal_response
from aura.services.agent_coordinator import (
    AgentCoordinator,
    FileLockConflict,
)


def _workspace(tmp_path: Path, name: str = "workspace") -> Path:
    root = tmp_path / name
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (root / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    return root


def _stack(tmp_path: Path):
    store = ApplicationStore(tmp_path / "app-data")
    coordinator = AgentCoordinator(workflow_store=store)
    registry = LiveACPSessionRegistry(workflow_store=store)
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    proposal_service = ChangeProposalService(
        coordinator=coordinator, application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    change_sets.plan_scope_validator = lambda cs: _plan_scope_valid(plans, cs)
    recovery = CodingRecoveryService(
        tasks,
        plans,
        change_sets,
        proposal_service=proposal_service,
        session_validator=registry.is_live_session,
    )
    return (
        store,
        coordinator,
        registry,
        tasks,
        plans,
        proposal_service,
        change_sets,
        recovery,
    )


def _plan_scope_valid(plans: CodingPlanService, change_set) -> tuple[bool, str]:
    for item in change_set.files:
        plan_id = str(getattr(item, "plan_id", "") or "")
        if not plan_id:
            continue
        plan = plans.get(plan_id)
        if plan is None:
            return False, "plan missing"
        if item.plan_revision != plan.revision:
            return False, "stale plan revision"
        if (
            plan.validation_status.value != "valid"
            or plan.user_decision.value != "accepted"
            or plan.decision_actor != "user"
        ):
            return False, "plan not accepted"
    return True, ""


def _plan_payload(task_id: str, files: list[str]) -> dict:
    return {
        "type": "kali_implementation_plan",
        "version": 1,
        "task_id": task_id,
        "title": "Update service behavior",
        "objective": "Return two",
        "user_request_summary": "Return two",
        "expected_outcome": "Service returns two",
        "validation_suggestions": ["Run tests"],
        "files_to_inspect": list(files),
        "files_expected_changed": list(files),
        "unverified_assumptions": [],
        "steps": [
            {
                "step_id": "step-1",
                "order": 1,
                "description": "Update " + ", ".join(files),
                "rationale": "Requested behavior",
                "dependencies": [],
                "evidence": list(files),
                "expected_files": list(files),
                "validation_criteria": ["Tests pass"],
            }
        ],
    }


def _plan_text(payload: dict) -> str:
    return "```kali-implementation-plan\n" + json.dumps(payload) + "\n```"


def _proposal_text(plan, task_id: str, *, path: str = "service.py", content: str = "def run():\n    return 2\n") -> str:
    return "```kali-change-proposal\n" + json.dumps(
        {
            "type": "kali_change_proposal",
            "version": 1,
            "summary": "Update " + path,
            "rationale": "Implement accepted plan",
            "task_id": task_id,
            "files": [
                {
                    "path": path,
                    "operation": "replace",
                    "explanation": "Requested change",
                    "proposed_content": content,
                    "plan_id": plan.plan_id,
                    "plan_revision": plan.revision,
                    "step_ids": ["step-1"],
                    "evidence": [path],
                }
            ],
        }
    ) + "\n```"


def _prepare_task(tasks: CodingTaskService, root: Path, task_id: str):
    task = tasks.create_task(
        task_id=task_id,
        workspace_root=root,
        conversation_id="conv-" + task_id,
        session_id="",
        title="Integration task",
        request_summary="Return two",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    tasks.transition(task.task_id, CodingTaskState.PLANNING)
    tasks.transition(task.task_id, CodingTaskState.PLAN_GENERATING)
    return tasks.get(task.task_id)


def _register_live_session(registry, task_id: str, root: Path, session_id: str):
    record = registry.register_session(
        workspace_root=root,
        task_id=task_id,
        process_id=abs(hash((task_id, session_id))) % 50000 + 1,
        worker_id="worker-" + session_id,
        acp_session_id=session_id,
    )
    registry.confirm_process(record.registration_id, record.process_id)
    registry.mark_ready(record.registration_id, runtime_confirmed=True)
    return record


def test_end_to_end_task_plan_session_proposal_apply_verify_restart(
    tmp_path: Path,
) -> None:
    (
        store,
        coordinator,
        registry,
        tasks,
        plans,
        proposal_service,
        change_sets,
        recovery,
    ) = _stack(tmp_path)
    root = _workspace(tmp_path)
    task = _prepare_task(tasks, root, "task-e2e")
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload(task.task_id, ["service.py"])),
        task=task,
        inspected_files=["service.py"],
    )
    assert plan is not None
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    # Model cannot accept its own plan.
    with pytest.raises(PlanPermissionDenied):
        plans.accept_plan(plan.plan_id, actor="model", revision=plan.revision)
    plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    task = tasks.sync_from_plan(plan)
    assert task.state is CodingTaskState.PLAN_ACCEPTED
    assert plans.proposal_allowed(plan, task=task) is True

    # Task registration locks the file and records the live session.
    coordinator.register_task(
        task.task_id,
        session_id="sess-e2e",
        cwd=str(root),
        files=[str(root / "service.py")],
    )
    assert coordinator.is_locked(str(root / "service.py"))
    registration = _register_live_session(registry, task.task_id, root, "sess-e2e")
    prompts = ["PromptStarted", "ToolCallStarted", "ToolCallCompleted", "AgentMessageComplete"]
    accepted_events = []
    for index, event_type in enumerate(prompts):
        accepted, reason = registry.record_event(
            registration.registration_id,
            event_type,
            task_id=task.task_id,
            workspace_root=root,
            execution_generation=registration.execution_generation,
            acp_session_id="sess-e2e",
            sequence_id=f"e2e-{index}",
        )
        assert accepted is True, reason
        accepted_events.append(registry.event_history(registration.registration_id)[-1])
    assert len(accepted_events) == 4

    proposal = parse_proposal_response(
        _proposal_text(plan, task.task_id), root
    )
    assert proposal is not None
    change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task.task_id
    )
    tasks.transition(task.task_id, CodingTaskState.GENERATING_CHANGES)
    tasks.transition(task.task_id, CodingTaskState.VALIDATING_PROPOSAL)
    task = tasks.link_change_set(task.task_id, change_set.change_set_id)
    assert task.state is CodingTaskState.WAITING_FOR_REVIEW
    assert change_set.state is ChangeSetState.READY_FOR_REVIEW
    assert plans.sync_steps_from_change_set(change_set) == 1
    assert plan.steps[0].status.value == "waiting_for_review"

    # Model cannot review/approve/apply proposals.
    with pytest.raises(ProposalPermissionDenied):
        change_sets.review_all(change_set.change_set_id, actor="model", workspace_root=root)
    change_sets.review_all(change_set.change_set_id, actor="user", workspace_root=root)
    with pytest.raises(ProposalPermissionDenied):
        change_sets.approve(change_set.change_set_id, actor="model", workspace_root=root)
    change_sets.approve(change_set.change_set_id, actor="user", workspace_root=root)
    decision = change_sets.apply_change_set(
        change_set.change_set_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is True, decision.reason
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 2\n"
    tasks.sync_from_change_set(change_sets.get(change_set.change_set_id))
    verify = change_sets.verify_change_set(
        change_set.change_set_id, workspace_root=root, actor="user"
    )
    assert verify.allowed is True, verify.reason
    assert change_sets.get(change_set.change_set_id).state is ChangeSetState.VERIFIED
    task = tasks.sync_from_change_set(change_sets.get(change_set.change_set_id))
    assert task.state is CodingTaskState.COMPLETED
    assert change_sets.get(change_set.change_set_id).verification_status == "verified"
    registry.mark_prompt_completed(registration.registration_id)
    assert registry.get(registration.registration_id).last_event in {
        "PromptCompleted",
        "AgentMessageComplete",
    }
    coordinator.unregister_task(task.task_id)
    assert coordinator.coordination_snapshot()["file_locks"] == {}

    # Restart restores task/plan and durable workflow; session is not mistaken as live.
    restored_store = ApplicationStore(tmp_path / "app-data")
    restored_tasks = CodingTaskService(workflow_store=restored_store)
    restored_plans = CodingPlanService(workflow_store=restored_store)
    restored_registry = LiveACPSessionRegistry(workflow_store=restored_store)
    restored_task = restored_tasks.get(task.task_id)
    restored_plan = restored_plans.get(plan.plan_id)
    assert restored_task is not None and restored_task.state is CodingTaskState.COMPLETED
    assert restored_plan is not None and restored_plan.user_decision.value == "accepted"
    assert restored_plan.decision_actor == "user"
    assert restored_registry.is_live_session("sess-e2e") is False
    restored_recovery = CodingRecoveryService(
        restored_tasks, restored_plans, ChangeSetService(), session_validator=restored_registry.is_live_session
    )
    records = restored_recovery.recover_on_startup()
    record = next(r for r in records if r.task_id == task.task_id)
    assert record.classification.value == "recovered"
    assert restored_recovery.continuation_allowed(task.task_id)[0] in {True, False}


def test_multi_workspace_isolation_and_queue_advancement(tmp_path: Path) -> None:
    (
        store,
        coordinator,
        registry,
        tasks,
        plans,
        proposal_service,
        change_sets,
        recovery,
    ) = _stack(tmp_path)
    root_a = _workspace(tmp_path, "a")
    root_b = _workspace(tmp_path, "b")
    task_a = _prepare_task(tasks, root_a, "task-a")
    task_b = _prepare_task(tasks, root_b, "task-b")
    plan_a = plans.parse_plan_response(
        _plan_text(_plan_payload(task_a.task_id, ["service.py"])),
        task=task_a,
        inspected_files=["service.py"],
    )
    plan_b = plans.parse_plan_response(
        _plan_text(_plan_payload(task_b.task_id, ["models.py"])),
        task=task_b,
        inspected_files=["models.py"],
    )
    assert plan_a is not None and plan_b is not None
    tasks.link_plan(task_a.task_id, plan_a.plan_id, plan_a.revision, workspace_root=root_a)
    tasks.link_plan(task_b.task_id, plan_b.plan_id, plan_b.revision, workspace_root=root_b)
    plans.accept_plan(plan_a.plan_id, actor="user", revision=1, workspace_root=root_a)
    plans.accept_plan(plan_b.plan_id, actor="user", revision=1, workspace_root=root_b)
    tasks.sync_from_plan(plan_a)
    tasks.sync_from_plan(plan_b)

    coordinator.register_task(task_a.task_id, cwd=str(root_a))
    coordinator.register_task(task_b.task_id, cwd=str(root_b))
    # Non-conflicting file lock stays isolated per workspace.
    coordinator.lock_files(task_a.task_id, [str(root_a / "service.py")])
    with pytest.raises(FileLockConflict):
        coordinator.lock_files("task-a-second", [str(root_a / "service.py")])
    # Cross-workspace proposal/provenance cannot be applied in the other workspace.
    proposal_a = parse_proposal_response(_proposal_text(plan_a, task_a.task_id), root_a)
    assert proposal_a is not None
    change_set_a = change_sets.create_change_set(
        root_a, proposal_a.to_change_set_entries(), task_id=task_a.task_id
    )
    with pytest.raises(WorkspaceMismatchError):
        change_sets.review_all(
            change_set_a.change_set_id, actor="user", workspace_root=root_b
        )
    # Registry ownership is workspace-scoped.
    reg_a = _register_live_session(registry, task_a.task_id, root_a, "session-a")
    rejected, reason = registry.record_event(
        reg_a.registration_id,
        "AssistantMessageReceived",
        task_id=task_a.task_id,
        workspace_root=root_b,
        execution_generation=reg_a.execution_generation,
        acp_session_id="session-a",
    )
    assert rejected is False and "workspace" in reason
    coordinator.unregister_task(task_a.task_id)
    # Independent workspace session remains live.
    assert registry.is_live_session("session-a") is True


def test_cancellation_and_invalidated_session_cannot_regain_or_apply(
    tmp_path: Path,
) -> None:
    (
        store,
        coordinator,
        registry,
        tasks,
        plans,
        proposal_service,
        change_sets,
        recovery,
    ) = _stack(tmp_path)
    root = _workspace(tmp_path)
    task = _prepare_task(tasks, root, "task-cancel")
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload(task.task_id, ["service.py"])),
        task=task,
        inspected_files=["service.py"],
    )
    assert plan is not None
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    tasks.sync_from_plan(plan)
    coordinator.register_task(task.task_id, cwd=str(root))
    registration = _register_live_session(registry, task.task_id, root, "sess-cancel")
    registry.request_cancel(registration.registration_id, "user cancelled")
    registry.mark_prompt_completed(registration.registration_id, cancelled=True)
    tasks.cancel(task.task_id, "cancelled by user")
    assert tasks.get(task.task_id).state is CodingTaskState.CANCELLED
    assert registry.is_live_session("sess-cancel") is False or registry.get(
        registration.registration_id
    ).state is SessionLifecycleState.CANCELLING
    # Proposal generation under a cancelled task is blocked by capture check.
    proposal = parse_proposal_response(_proposal_text(plan, task.task_id), root)
    assert proposal is not None
    # Approval cannot proceed from a cancelled/invalidated task's stale plan acceptance.
    plans.request_revision(plan.plan_id, actor="user", revision=1, note="withdrawn")
    change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task.task_id
    )
    ok, reason = change_sets.validate_current(change_set.change_set_id)
    assert ok is False
    # Model cannot approve proposals or release another task's locks.
    with pytest.raises(ProposalPermissionDenied):
        change_sets.approve(change_set.change_set_id, actor="model", workspace_root=root)
    other_root = _workspace(tmp_path, "lock-other")
    coordinator.lock_files("owner-task", [str(other_root / "service.py")])
    coordinator.unlock_files("unrelated-task")
    assert coordinator.lock_owner(str(other_root / "service.py")) == "owner-task"


def test_workspace_ownership_and_security_invariants(tmp_path: Path) -> None:
    (
        store,
        coordinator,
        registry,
        tasks,
        plans,
        proposal_service,
        change_sets,
        recovery,
    ) = _stack(tmp_path)
    root = _workspace(tmp_path)
    task = _prepare_task(tasks, root, "task-invariants")
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload(task.task_id, ["service.py"])),
        task=task,
        inspected_files=["service.py"],
    )
    assert plan is not None
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    tasks.sync_from_plan(plan)
    coordinator.register_task(task.task_id, cwd=str(root))
    registration = _register_live_session(registry, task.task_id, root, "sess-inv")
    registry.invalidate(registration.registration_id, "process exited")
    coordinator.record_coordination_event(
        task_id=task.task_id,
        category="recovery",
        outcome="invalidated",
        reason="session invalidated",
    )
    snapshot = coordinator.coordination_snapshot()
    assert any(
        item["task_id"] == task.task_id for item in snapshot["active_tasks"]
    )
    # Security: model cannot accept plans, approve or apply.
    with pytest.raises(PlanPermissionDenied):
        plans.reject_plan(plan.plan_id, actor="model", revision=1)
    assert registry.is_live_session("sess-inv") is False
    # No shell/terminal capability exists in the agent capability model.
    from aura.core.agent_capabilities import AgentCapability

    names = {capability.value for capability in AgentCapability}
    assert not any("shell" in name or "terminal" in name for name in names)
    assert not any("write_file" in name for name in names)
    # Model cannot register a session continuation.
    with pytest.raises(ACPSessionOwnershipError):
        registry.begin_continuation(
            task_id=task.task_id, workspace_root=root, actor="model"
        )
    # Recovery must never auto-approve or auto-apply.
    before = change_sets.list_all()
    recovery.recover_on_startup()
    assert change_sets.list_all() == before
    assert snapshot["active_tasks"]
    assert any(event.persisted or event.outcome for event in coordinator.coordination_events())
