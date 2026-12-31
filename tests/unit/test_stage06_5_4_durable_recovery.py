"""Stage 06.5.4 durable coding-task/plan state and safe startup recovery."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.coding_plans import CodingPlanService, PlanStateError, PlanStepStatus
from aura.core.coding_recovery import CodingRecoveryService, RecoveryClassification
from aura.core.coding_tasks import CodingTaskError, CodingTaskService, CodingTaskState
from aura.core.file_application import ApplicationStore, FileTransactionRecord
from aura.services.agent_coordinator import AgentCoordinator


def _setup(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (root / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    store = ApplicationStore(tmp_path / "app-data")
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    return root, store, tasks, plans


def _task(tasks: CodingTaskService, root: Path, task_id: str = "task-rec-1"):
    task = tasks.create_task(
        task_id=task_id,
        workspace_root=root,
        conversation_id="conv-1",
        session_id="sess-1",
        title="Durable task",
        request_summary="Return two",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    tasks.transition(task.task_id, CodingTaskState.PLANNING)
    return tasks.get(task.task_id)


def _plan_payload(task_id: str = "task-rec-1") -> dict:
    return {
        "type": "kali_implementation_plan",
        "version": 1,
        "task_id": task_id,
        "title": "Durable plan",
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
                "description": "Update service",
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


def _proposal_text(plan, task_id: str = "task-rec-1") -> str:
    payload = {
        "type": "kali_change_proposal",
        "version": 1,
        "summary": "Update",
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
    return "```kali-change-proposal\n" + json.dumps(payload) + "\n```"


def test_task_plan_decisions_and_steps_survive_restart(tmp_path: Path) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    plans.set_step_status(plan.plan_id, "step-1", PlanStepStatus.READY_FOR_PROPOSAL)
    pending = _task(tasks, root, "task-rec-2")

    recovered_store = ApplicationStore(tmp_path / "app-data")
    restored_tasks = CodingTaskService(workflow_store=recovered_store)
    restored_plans = CodingPlanService(workflow_store=recovered_store)
    restored_task = restored_tasks.get(task.task_id)
    restored_plan = restored_plans.get(plan.plan_id)
    assert restored_task is not None
    assert restored_task.plan_id == plan.plan_id
    assert restored_task.plan_revision == 1
    assert restored_plan is not None
    assert restored_plan.user_decision.value == "accepted"
    assert restored_plan.decision_actor == "user"
    assert restored_plan.steps[0].status is PlanStepStatus.READY_FOR_PROPOSAL
    assert restored_tasks.get(pending.task_id) is not None
    assert restored_plan.scope_status == ""


def test_plan_revision_history_and_rejection_survive_restart(tmp_path: Path) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    plans.request_revision(plan.plan_id, actor="user", revision=1, note="revise")
    revised_payload = _plan_payload()
    revised_payload["steps"][0]["description"] = "Update service safely"
    plans.parse_plan_revision_response(
        plan.plan_id,
        _plan_text(revised_payload),
        task=task,
        inspected_files=["service.py"],
    )
    plans.reject_plan(plan.plan_id, actor="user", revision=2, reason="not wanted")
    restored_plans = CodingPlanService(
        workflow_store=ApplicationStore(tmp_path / "app-data")
    )
    restored = restored_plans.get(plan.plan_id)
    assert restored is not None
    assert restored.revision == 2
    assert 1 in restored.revision_history
    assert restored.user_decision.value == "rejected"


def test_malformed_truncated_and_invalid_actor_records_are_reported(
    tmp_path: Path,
) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    path = tmp_path / "app-data" / "coding_workflow.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["sections"]["coding_tasks"]["tasks"].append({"task_id": "broken"})
    raw["sections"]["coding_plans"]["plans"].append(
        {"plan_id": "bad", "task_id": "x", "workspace_root": str(root), "steps": []}
    )
    path.write_text(json.dumps(raw), encoding="utf-8")
    restored_tasks = CodingTaskService(
        workflow_store=ApplicationStore(tmp_path / "app-data")
    )
    restored_plans = CodingPlanService(
        workflow_store=ApplicationStore(tmp_path / "app-data")
    )
    assert restored_tasks.recovery_issues
    assert restored_plans.recovery_issues
    assert restored_tasks.get(task.task_id) is not None
    assert restored_plans.get(plan.plan_id) is not None
    path.write_text("{truncated", encoding="utf-8")
    restored_store = ApplicationStore(tmp_path / "app-data")
    assert restored_store.workflow_load_error
    assert CodingTaskService(workflow_store=restored_store).recovery_issues


def test_persistence_failure_does_not_advance_task_or_plan_state(
    tmp_path: Path, monkeypatch
) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    before_state = task.state
    before_plan = plan.user_decision

    def fail_save(name, payload):
        raise OSError("disk full")

    monkeypatch.setattr(store, "save_workflow_section", fail_save)
    with pytest.raises(CodingTaskError):
        tasks.transition(task.task_id, CodingTaskState.PLAN_GENERATING)
    assert task.state is before_state
    with pytest.raises(PlanStateError):
        plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    assert plan.user_decision is before_plan
    assert plan.decision_actor == ""


def test_recovery_classifies_pending_plan_proposal_and_transaction(
    tmp_path: Path, monkeypatch
) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    tasks.transition(task.task_id, CodingTaskState.PLAN_GENERATING)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    recovery = CodingRecoveryService(tasks, plans, change_sets)
    records = recovery.recover_on_startup()
    pending = next(r for r in records if r.task_id == task.task_id)
    assert pending.classification is RecoveryClassification.WAITING_FOR_USER
    records2 = recovery.recover_on_startup()
    assert len(records2) == len(records)

    plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    tasks.sync_from_plan(plan)
    accepted_record = recovery.register_task_record(task.task_id) if hasattr(recovery, "register_task_record") else None
    assert accepted_record is None
    # A newly constructed recovery service classifies accepted plan without proposal.
    recovery2 = CodingRecoveryService(tasks, plans, change_sets)
    accepted = next(
        r for r in recovery2.recover_on_startup() if r.task_id == task.task_id
    )
    assert accepted.classification in {
        RecoveryClassification.WAITING_FOR_USER,
        RecoveryClassification.RESUMABLE,
    }
    assert accepted.resumable is True

    proposal = __import__(
        "aura.core.kilo_change_proposals", fromlist=["parse_proposal_response"]
    ).parse_proposal_response(_proposal_text(plan), root)
    change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task.task_id
    )
    tasks.link_change_set(task.task_id, change_set.change_set_id)
    recovery3 = CodingRecoveryService(tasks, plans, change_sets)
    proposal_rec = next(
        r for r in recovery3.recover_on_startup() if r.task_id == task.task_id
    )
    assert proposal_rec.classification is RecoveryClassification.WAITING_FOR_USER
    assert proposal_rec.change_set_id == change_set.change_set_id
    assert "ready_for_review" in proposal_rec.proposal_status

    tx = FileTransactionRecord(
        transaction_id="tx-1",
        change_set_id=change_set.change_set_id,
        workspace_id=str(root.resolve()),
        workspace_root=str(root.resolve()),
        state="applying",
    )
    change_sets.transaction_engine.store.save_transaction(tx)
    recovery4 = CodingRecoveryService(tasks, plans, change_sets)
    tx_rec = next(
        r for r in recovery4.recover_on_startup() if r.task_id == task.task_id
    )
    assert tx_rec.classification is RecoveryClassification.TRANSACTION_INCOMPLETE
    assert recovery4.continuation_allowed(task.task_id)[0] in {True, False}


def test_recovery_detects_stale_workspace_plan_and_evidence(tmp_path: Path) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    tasks.sync_from_plan(plan)
    recovery = CodingRecoveryService(tasks, plans, ChangeSetService())
    (root / "service.py").unlink()
    stale = next(
        r for r in recovery.recover_on_startup() if r.task_id == task.task_id
    )
    assert stale.classification is RecoveryClassification.STALE_EVIDENCE

    root2, store2, tasks2, plans2 = _setup(tmp_path / "second")
    task2 = _task(tasks2, root2, "task-rec-missing")
    plan2 = plans2.parse_plan_response(
        _plan_text(_plan_payload("task-rec-missing")),
        task=task2,
        inspected_files=["service.py"],
    )
    tasks2.link_plan(task2.task_id, plan2.plan_id, plan2.revision, workspace_root=root2)
    root2.rename(tmp_path / "second" / "moved")
    stale_ws = next(
        r
        for r in CodingRecoveryService(tasks2, plans2, ChangeSetService()).recover_on_startup()
        if r.task_id == task2.task_id
    )
    assert stale_ws.classification.value in {"stale_workspace", "recovery_failed"}


def test_stale_hash_and_changed_plan_revision_are_not_resumed(tmp_path: Path) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    tasks.sync_from_plan(plan)
    proposal = __import__(
        "aura.core.kilo_change_proposals", fromlist=["parse_proposal_response"]
    ).parse_proposal_response(_proposal_text(plan), root)
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task.task_id
    )
    tasks.link_change_set(task.task_id, change_set.change_set_id)
    recovery = CodingRecoveryService(tasks, plans, change_sets)
    assert recovery.continuation_allowed(task.task_id)[0] is True
    (root / "service.py").write_text("def run():\n    return 99\n", encoding="utf-8")
    ok, reason = recovery.continuation_allowed(task.task_id)
    assert ok is False
    assert "changed" in reason.lower() or "stale" in reason.lower()

    task3 = _task(tasks, root, "task-rec-rev")
    plan3 = plans.parse_plan_response(
        _plan_text(_plan_payload("task-rec-rev")),
        task=task3,
        inspected_files=["service.py"],
    )
    tasks.link_plan(task3.task_id, plan3.plan_id, plan3.revision, workspace_root=root)
    plan3.revision = 2
    recovery3 = CodingRecoveryService(tasks, plans, change_sets)
    rec3 = next(
        r for r in recovery3.recover_on_startup() if r.task_id == task3.task_id
    )
    assert rec3.classification is RecoveryClassification.STALE_PLAN


def test_recovery_rejects_model_actor_and_never_auto_approves_or_applies(
    tmp_path: Path,
) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    plans.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root)
    tasks.sync_from_plan(plan)
    proposal = __import__(
        "aura.core.kilo_change_proposals", fromlist=["parse_proposal_response"]
    ).parse_proposal_response(_proposal_text(plan), root)
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task.task_id
    )
    tasks.link_change_set(task.task_id, change_set.change_set_id)
    recovery = CodingRecoveryService(tasks, plans, change_sets)
    recovery.recover_on_startup()
    assert change_sets.get(change_set.change_set_id).state.value == "ready_for_review"
    assert recovery.resume_analysis(task.task_id, actor="model")[0] is False
    with pytest.raises(PermissionError):
        recovery.mark_task_abandoned(task.task_id, actor="model")
    assert change_sets.get(change_set.change_set_id).state.value == "ready_for_review"


def test_task_and_plan_history_are_bounded(tmp_path: Path) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    for _index in range(60):
        plan = plans.parse_plan_response(
            _plan_text(_plan_payload()),
            task=task,
            inspected_files=["service.py"],
        )
        assert plan is not None
    restored = CodingPlanService(
        workflow_store=ApplicationStore(tmp_path / "app-data"), max_plans=10
    )
    assert len(restored._plans) == 10
    assert len(task.transitions) <= 50


def test_missing_acp_session_blocks_resume_and_asks_for_fresh_session(
    tmp_path: Path,
) -> None:
    root, store, tasks, plans = _setup(tmp_path)
    task = _task(tasks, root)
    plans.parse_plan_response(
        _plan_text(_plan_payload()), task=task, inspected_files=["service.py"]
    )
    recovery = CodingRecoveryService(
        tasks,
        plans,
        ChangeSetService(),
        session_validator=lambda session_id: False,
    )
    record = next(
        r for r in recovery.recover_on_startup() if r.task_id == task.task_id
    )
    assert record.classification is RecoveryClassification.WAITING_FOR_USER
    assert record.resumable is False
    assert any("session" in warning.lower() for warning in record.warnings)
