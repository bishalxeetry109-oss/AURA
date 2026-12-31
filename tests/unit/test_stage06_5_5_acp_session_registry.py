"""Stage 06.5.5 live ACP session registry, event correlation and continuation."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.core.acp_session_registry import (
    ACPSessionOwnershipError,
    DuplicateACPSessionError,
    LiveACPSessionRegistry,
    SessionLifecycleState,
    continuation_context_prefix,
)
from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.coding_plans import CodingPlanService
from aura.core.coding_recovery import CodingRecoveryService
from aura.core.coding_tasks import CodingTaskService, CodingTaskState
from aura.core.file_application import ApplicationStore
from aura.core.kilo_change_proposals import parse_proposal_response
from aura.services.agent_coordinator import AgentCoordinator


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    return root


def _plan_payload(task_id: str = "task-055") -> dict:
    return {
        "type": "kali_implementation_plan",
        "version": 1,
        "task_id": task_id,
        "title": "Update service",
        "objective": "Return two",
        "user_request_summary": "Return two",
        "expected_outcome": "Service returns two",
        "validation_suggestions": ["Run tests"],
        "files_to_inspect": ["service.py"],
        "files_expected_changed": ["service.py"],
        "unverified_assumptions": [],
        "steps": [
            {
                "step_id": "step-1",
                "order": 1,
                "description": "Change service",
                "rationale": "Requested",
                "dependencies": [],
                "evidence": ["service.py"],
                "expected_files": ["service.py"],
                "validation_criteria": ["Tests pass"],
            }
        ],
    }


def _plan_text(payload: dict) -> str:
    return "```kali-implementation-plan\n" + json.dumps(payload) + "\n```"


def _proposal_text(plan, task_id: str = "task-055") -> str:
    return "```kali-change-proposal\n" + json.dumps(
        {
            "type": "kali_change_proposal",
            "version": 1,
            "summary": "Update service",
            "rationale": "Implement plan",
            "task_id": task_id,
            "files": [
                {
                    "path": "service.py",
                    "operation": "replace",
                    "explanation": "Return two",
                    "proposed_content": "def run():\n    return 2\n",
                    "plan_id": plan.plan_id,
                    "plan_revision": plan.revision,
                    "step_ids": ["step-1"],
                    "evidence": ["service.py"],
                }
            ],
        }
    ) + "\n```"


def _recover_setup(tmp_path: Path):
    root = _workspace(tmp_path)
    store = ApplicationStore(tmp_path / "app-data")
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    task = tasks.create_task(
        task_id="task-055",
        workspace_root=root,
        conversation_id="conv-1",
        session_id="old-session",
        title="Continue task",
        request_summary="Return two",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    tasks.transition(task.task_id, CodingTaskState.PLANNING)
    tasks.transition(task.task_id, CodingTaskState.PLAN_GENERATING)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    tasks.sync_from_plan(plan)
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    registry = LiveACPSessionRegistry(workflow_store=store)
    recovery = CodingRecoveryService(
        tasks,
        plans,
        change_sets,
        session_validator=registry.is_live_session,
    )
    return root, store, tasks, plans, change_sets, registry, recovery, task, plan


def test_registry_registration_lifecycle_and_duplicate_detection(tmp_path: Path) -> None:
    registry = LiveACPSessionRegistry()
    root = _workspace(tmp_path)
    record = registry.register_session(
        workspace_root=root,
        task_id="task-1",
        worker_id="worker-1",
        process_id=1234,
        model="model-a",
        acp_session_id="sess-1",
    )
    assert record.state is SessionLifecycleState.STARTING
    assert not record.runtime_confirmed
    with pytest.raises(ACPSessionOwnershipError):
        registry.mark_ready(record.registration_id, runtime_confirmed=False)
    with pytest.raises(DuplicateACPSessionError):
        registry.register_session(
            workspace_root=root,
            task_id="task-2",
            process_id=1234,
            acp_session_id="sess-1",
        )
    registry.confirm_process(record.registration_id, 1234)
    registry.mark_ready(record.registration_id, runtime_confirmed=True)
    assert registry.is_live_session("sess-1") is True
    assert registry.list_active("task-1"[0:0] or "task-1") == [record]

    # Failed initialization can be invalidated; stale registration is not live.
    failed = registry.register_session(
        workspace_root=root, task_id="task-3", worker_id="worker-3"
    )
    registry.invalidate(failed.registration_id, "initialization failed")
    assert registry.get(failed.registration_id).valid is False
    assert registry.is_live_session("") is False


def test_registry_persistence_invalidates_sessions_after_restart(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    store = ApplicationStore(tmp_path / "app-data")
    registry = LiveACPSessionRegistry(workflow_store=store)
    record = registry.register_session(
        workspace_root=root,
        task_id="task-persist",
        process_id=4321,
        acp_session_id="sess-persist",
    )
    registry.confirm_process(record.registration_id, 4321)
    registry.mark_ready(record.registration_id, runtime_confirmed=True)
    registry.record_event(
        record.registration_id,
        "PromptStarted",
        task_id="task-persist",
        workspace_root=root,
        execution_generation=record.execution_generation,
        acp_session_id="sess-persist",
    )
    assert registry.is_live_session("sess-persist") is True
    restored = LiveACPSessionRegistry(workflow_store=ApplicationStore(tmp_path / "app-data"))
    restored_record = restored.get(record.registration_id)
    assert restored_record is not None
    assert restored_record.state is SessionLifecycleState.INVALIDATED
    assert restored_record.valid is False
    assert restored_record.process_id == 0
    assert restored.is_live_session("sess-persist") is False


def test_registry_event_correlation_duplicate_late_and_mismatch(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    registry = LiveACPSessionRegistry()
    record = registry.register_session(
        workspace_root=root,
        task_id="task-1",
        process_id=99,
        acp_session_id="sess-1",
    )
    registry.confirm_process(record.registration_id, 99)
    registry.mark_ready(record.registration_id, runtime_confirmed=True)
    accepted, reason = registry.record_event(
        record.registration_id,
        "ToolCallStarted",
        task_id="task-1",
        workspace_root=root,
        execution_generation=record.execution_generation,
        acp_session_id="sess-1",
        sequence_id="evt-1",
    )
    assert accepted is True and reason == ""
    duplicate, reason = registry.record_event(
        record.registration_id,
        "ToolCallStarted",
        task_id="task-1",
        workspace_root=root,
        execution_generation=record.execution_generation,
        sequence_id="evt-1",
    )
    assert duplicate is False
    assert "duplicate" in reason
    wrong_task, reason = registry.record_event(
        record.registration_id,
        "AssistantMessageReceived",
        task_id="task-other",
        workspace_root=root,
        execution_generation=record.execution_generation,
    )
    assert wrong_task is False and "task" in reason
    wrong_ws, reason = registry.record_event(
        record.registration_id,
        "AssistantMessageReceived",
        task_id="task-1",
        workspace_root=tmp_path,
        execution_generation=record.execution_generation,
    )
    assert wrong_ws is False and "workspace" in reason
    late, reason = registry.record_event(
        record.registration_id,
        "AssistantMessageReceived",
        task_id="task-1",
        workspace_root=root,
        execution_generation=record.execution_generation + 1,
    )
    assert late is False and "generation" in reason
    assert len(registry.event_history(record.registration_id)) == 5


def test_process_exit_never_implies_prompt_completion(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    registry = LiveACPSessionRegistry()
    record = registry.register_session(
        workspace_root=root,
        task_id="task-1",
        process_id=55,
        acp_session_id="sess-exit",
    )
    registry.confirm_process(record.registration_id, 55)
    registry.mark_ready(record.registration_id, runtime_confirmed=True)
    registry.mark_prompt_running(record.registration_id)
    terminated = registry.mark_process_exit(record.registration_id, reason="crashed")
    assert terminated.state is SessionLifecycleState.TERMINATED
    assert terminated.valid is False
    assert terminated.last_event == "ProcessExited"
    again = registry.mark_process_exit(record.registration_id, reason="duplicate")
    assert again.state is SessionLifecycleState.TERMINATED
    assert again.termination_reason == "crashed"
    accepted, reason = registry.record_event(
        record.registration_id,
        "AssistantMessageReceived",
        task_id="task-1",
        execution_generation=record.execution_generation,
    )
    assert accepted is False
    assert "not live" in reason


def test_registry_history_is_bounded_and_telemetry_failure_is_nonfatal(
    tmp_path: Path, monkeypatch
) -> None:
    root = _workspace(tmp_path)
    registry = LiveACPSessionRegistry(max_registrations=10, max_events=50)
    record = registry.register_session(
        workspace_root=root, task_id="task-bound", process_id=1
    )
    registry.confirm_process(record.registration_id, 1)
    registry.mark_ready(record.registration_id, runtime_confirmed=True)
    monkeypatch.setattr(
        registry, "_persist", lambda: setattr(registry, "last_persistence_error", "disk")
    )
    for index in range(80):
        registry.record_event(
            record.registration_id,
            "ToolCallCompleted",
            task_id="task-bound",
            workspace_root=root,
            execution_generation=record.execution_generation,
            sequence_id=f"e-{index}",
        )
    assert registry.last_persistence_error == "disk"
    assert len(registry.event_history()) <= 50
    for index in range(20):
        item = registry.register_session(
            workspace_root=root,
            task_id=f"extra-{index}",
            worker_id=f"w-{index}",
        )
        registry.invalidate(item.registration_id, "done")
    assert len(registry.list_registrations()) <= 10


def test_controlled_continuation_validates_and_requires_fresh_session(
    tmp_path: Path,
) -> None:
    (
        root,
        store,
        tasks,
        plans,
        change_sets,
        registry,
        recovery,
        task,
        plan,
    ) = _recover_setup(tmp_path)
    # Old persisted session is not live; continuation must register a new session.
    recovery.recover_on_startup()
    assert registry.is_live_session("old-session") is False
    ok, message, registration, context = recovery.prepare_continuation(
        task.task_id, registry, actor="user"
    )
    assert ok is True, message
    assert registration is not None
    assert registration.acp_session_id == ""
    assert registration.state is SessionLifecycleState.STARTING
    assert registration.execution_generation >= 1
    assert registry.is_live_session("old-session") is False
    assert context is not None
    assert context["continuation"] is True
    assert context["new_acp_session_required"] is True
    assert context["plan"]["revision"] == 1
    # Model cannot begin a user continuation or accept plans.
    ok_model, message, reg_model, _ = recovery.prepare_continuation(
        task.task_id, registry, actor="model"
    )
    assert ok_model is False and reg_model is None
    assert "user action" in message.lower()


def test_continuation_fails_for_stale_workspace_plan_acceptance_and_evidence(
    tmp_path: Path,
) -> None:
    (
        root,
        store,
        tasks,
        plans,
        change_sets,
        registry,
        recovery,
        task,
        plan,
    ) = _recover_setup(tmp_path)
    recovery.recover_on_startup()
    plan.validation_status = plan.validation_status.__class__("stale")
    ok, message, reg, _ = recovery.prepare_continuation(task.task_id, registry)
    assert ok is False and reg is None
    assert "no longer valid" in message.lower() or "plan" in message.lower()

    plan.validation_status = plan.validation_status.__class__("valid")
    plan.user_decision = plan.user_decision.__class__("rejected")
    ok, message, reg, _ = recovery.prepare_continuation(task.task_id, registry)
    assert ok is False and reg is None
    assert "accepted" in message.lower()

    plan.user_decision = plan.user_decision.__class__("accepted")
    plan.decision_actor = "model"
    ok, message, reg, _ = recovery.prepare_continuation(task.task_id, registry)
    assert ok is False and reg is None
    plan.decision_actor = "user"

    (root / "service.py").unlink()
    ok, message, reg, _ = recovery.prepare_continuation(task.task_id, registry)
    assert ok is False and reg is None
    assert "evidence" in message.lower() or "missing" in message.lower()


def test_changed_source_hash_and_conflicting_workspace_session_block_continuation(
    tmp_path: Path,
) -> None:
    (
        root,
        store,
        tasks,
        plans,
        change_sets,
        registry,
        recovery,
        task,
        plan,
    ) = _recover_setup(tmp_path)
    recovery.recover_on_startup()
    proposal = parse_proposal_response(_proposal_text(plan), root)
    change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task.task_id
    )
    tasks.link_change_set(task.task_id, change_set.change_set_id)
    assert recovery.continuation_allowed(task.task_id)[0] is True
    other = registry.register_session(
        workspace_root=root,
        task_id="conflicting-task",
        process_id=777,
        acp_session_id="other-session",
    )
    registry.confirm_process(other.registration_id, 777)
    registry.mark_ready(other.registration_id, runtime_confirmed=True)
    ok, message, reg, _ = recovery.prepare_continuation(task.task_id, registry)
    assert ok is False and reg is None
    assert "conflict" in message.lower() or "workspace" in message.lower()
    registry.invalidate(other.registration_id, "released")
    (root / "service.py").write_text("def run():\n    return 99\n", encoding="utf-8")
    ok, message, reg, _ = recovery.prepare_continuation(task.task_id, registry)
    assert ok is False and reg is None
    assert "changed" in message.lower() or "stale" in message.lower()


def test_context_reconstruction_is_bounded_and_marks_new_session(tmp_path: Path) -> None:
    root, store, tasks, plans, change_sets, registry, recovery, task, plan = _recover_setup(
        tmp_path
    )
    recovery.recover_on_startup()
    context = recovery.build_continuation_context(task.task_id)
    assert context is not None
    assert context["task_id"] == task.task_id
    assert context["objective"] == "Return two"
    assert context["plan"]["plan_id"] == plan.plan_id
    assert context["steps"][0]["step_id"] == "step-1"
    assert "durable task record" in context["provenance"]
    prefix = continuation_context_prefix(context)
    assert "new ACP session" in prefix
    assert len(prefix) < 9000
    assert "Return two" in prefix
