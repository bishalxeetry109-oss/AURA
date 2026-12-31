"""Stage 06.5.9 durable ChangeSet metadata and safe restart reconciliation."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.core.change_proposals import (
    ChangeProposalService,
    ProposalNotFound,
    ProposalPermissionDenied,
)
from aura.core.change_sets import (
    ChangeSetRecoveryClassification,
    ChangeSetService,
    ChangeSetState,
)
from aura.core.coding_plans import CodingPlanService
from aura.core.coding_recovery import CodingRecoveryService, RecoveryClassification
from aura.core.coding_tasks import CodingTaskService, CodingTaskState
from aura.core.file_application import ApplicationStore, FileTransactionRecord
from aura.services.agent_coordinator import AgentCoordinator


def _files(proposed: str = "def run():\n    return 2\n") -> list[dict]:
    return [
        {
            "file_path": "service.py",
            "original_content": "def run():\n    return 1\n",
            "proposed_content": proposed,
            "summary": "Return two",
        }
    ]


def _setup(tmp_path: Path, *, session_id: str = "sess-1"):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    app_data = tmp_path / "app-data"
    store = ApplicationStore(app_data)
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    task = tasks.create_task(
        task_id="task-059",
        workspace_root=root,
        conversation_id="conv-059",
        session_id=session_id,
        title="Durable ChangeSet task",
        request_summary="Return two",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    tasks.transition(task.task_id, CodingTaskState.PLANNING)
    coordinator = AgentCoordinator()
    proposals = ChangeProposalService(
        coordinator=coordinator, application_root=app_data
    )
    change_sets = ChangeSetService(proposals)
    return root, app_data, tasks, plans, change_sets


def _restart(app_data: Path):
    coordinator = AgentCoordinator()
    proposals = ChangeProposalService(
        coordinator=coordinator, application_root=app_data
    )
    change_sets = ChangeSetService(proposals)
    store = ApplicationStore(app_data)
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    return change_sets, tasks, plans, store


def _create(
    change_sets: ChangeSetService,
    root: Path,
    task_id: str = "task-059",
    *,
    plan_id: str = "",
    plan_revision: int = 0,
):
    files = _files()
    for item in files:
        item["plan_id"] = plan_id
        item["plan_revision"] = plan_revision
        item["step_ids"] = ["step-1"] if plan_id else []
        item["evidence"] = ["service.py"]
    return change_sets.create_change_set(
        root,
        files,
        task_id=task_id,
        summary="Return two",
        instruction="Update service",
    )


def _approved(change_sets: ChangeSetService, root: Path, task_id: str = "task-059"):
    change_set = _create(change_sets, root, task_id)
    change_sets.review_all(change_set.change_set_id, actor="user", workspace_root=root)
    change_sets.approve(change_set.change_set_id, actor="user", workspace_root=root)
    return change_sets.get(change_set.change_set_id)


def test_durable_metadata_is_bounded_and_omits_source_and_proposed_content(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _approved(change_sets, root)
    workflow = json.loads((app_data / "coding_workflow.json").read_text(encoding="utf-8"))
    section = workflow["sections"]["coding_changesets"]
    assert section["version"] == 1
    item = section["change_sets"][0]
    assert item["change_set_id"] == change_set.change_set_id
    assert item["task_id"] == "task-059"
    assert item["workspace_root"] == str(root.resolve())
    assert item["state"] == "approved"
    assert item["approval_status"] == "approved"
    assert item["files"][0]["proposal_id"]
    assert item["files"][0]["file_path"] == "service.py"
    assert item["files"][0]["original_hash"]
    assert item["files"][0]["proposed_hash"]
    raw = json.dumps(section)
    assert "proposed_content" not in raw
    assert "original_content" not in raw
    assert "instruction" not in raw
    assert "def run" not in raw
    assert change_sets.persistence_error == ""


def test_restart_loads_metadata_but_not_executable_change_set(tmp_path: Path) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _approved(change_sets, root)
    restarted, _tasks, _plans, store = _restart(app_data)
    assert restarted.get(change_set.change_set_id) is None
    assert restarted.list_all() == []
    recovered = restarted.get_recovered(change_set.change_set_id)
    assert recovered is not None
    assert recovered.state == "approved"
    assert recovered.historical_approval_status == "approved"
    assert recovered.files[0]["original_hash"]
    assert "proposed_content" not in recovered.to_safe_dict()["files"][0]
    with pytest.raises(ProposalNotFound):
        restarted.apply_change_set(
            change_set.change_set_id, workspace_root=root, actor="user"
        )


def test_approved_metadata_requires_fresh_review_and_approval_after_restart(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _approved(change_sets, root)
    restarted, recovered_tasks, recovered_plans, _store = _restart(app_data)
    records = restarted.reconcile_recovered_metadata(
        recovered_tasks, recovered_plans
    )
    record = next(item for item in records if item.change_set_id == change_set.change_set_id)
    assert record.recovery_classification == (
        ChangeSetRecoveryClassification.NEEDS_USER_REVIEW.value
    )
    assert record.historical_approval_status == "approved"
    assert record.approval_status == "requires_reapproval"
    assert record.requires_reapproval is True
    assert record.state == "ready_for_review"
    assert record.historical_state == "approved"
    assert restarted.get(change_set.change_set_id) is None
    with pytest.raises(ProposalNotFound):
        restarted.apply_change_set(
            change_set.change_set_id, workspace_root=root, actor="user"
        )

    # A brand new explicit approval workflow works after restart; old approval never grants access.
    fresh = _create(restarted, root, task_id="task-059")
    restarted.review_all(fresh.change_set_id, actor="user", workspace_root=root)
    restarted.approve(fresh.change_set_id, actor="user", workspace_root=root)
    assert restarted.get(fresh.change_set_id).state is ChangeSetState.APPROVED
    assert restarted.get(fresh.change_set_id).approval_status == "approved"


def test_pending_metadata_returns_to_review_without_auto_permission(tmp_path: Path) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _create(change_sets, root)
    restarted, recovered_tasks, recovered_plans, _store = _restart(app_data)
    record = next(
        item
        for item in restarted.reconcile_recovered_metadata(
            recovered_tasks, recovered_plans
        )
        if item.change_set_id == change_set.change_set_id
    )
    assert record.recovery_classification == "needs_user_review"
    assert record.approval_status == "not_approved"
    assert record.state == "ready_for_review"
    assert record.requires_reapproval is False
    assert restarted.get(change_set.change_set_id) is None


def test_stale_source_and_stale_plan_reject_recovered_review_eligibility(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _create(change_sets, root)
    (root / "service.py").write_text("def run():\n    return 99\n", encoding="utf-8")
    restarted, recovered_tasks, recovered_plans, _store = _restart(app_data)
    record = next(
        item
        for item in restarted.reconcile_recovered_metadata(
            recovered_tasks, recovered_plans
        )
        if item.change_set_id == change_set.change_set_id
    )
    assert record.recovery_classification == "stale_source"
    assert restarted.get(change_set.change_set_id) is None

    root2, app_data2, tasks2, plans2, change_sets2 = _setup(tmp_path / "plan")
    payload = {
        "type": "kali_implementation_plan",
        "version": 1,
        "task_id": "task-059",
        "title": "Plan",
        "objective": "Return two",
        "user_request_summary": "Return two",
        "expected_outcome": "Return two",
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
    task2 = tasks2.get("task-059")
    plan = plans2.parse_plan_response(
        "```kali-implementation-plan\n" + json.dumps(payload) + "\n```",
        task=task2,
        inspected_files=["service.py"],
    )
    tasks2.link_plan(task2.task_id, plan.plan_id, plan.revision, workspace_root=root2)
    plans2.accept_plan(plan.plan_id, actor="user", revision=1, workspace_root=root2)
    cs2_service = ChangeSetService(
        ChangeProposalService(
            coordinator=AgentCoordinator(), application_root=app_data2
        )
    )
    cs2 = _create(
        cs2_service,
        root2,
        plan_id=plan.plan_id,
        plan_revision=plan.revision,
    )
    workflow_path = app_data2 / "coding_workflow.json"
    workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
    for raw_plan in workflow["sections"]["coding_plans"]["plans"]:
        if raw_plan["plan_id"] == plan.plan_id:
            raw_plan["revision"] = 2
    workflow_path.write_text(json.dumps(workflow), encoding="utf-8")
    restarted2, recovered_tasks2, recovered_plans2, _store2 = _restart(app_data2)
    record2 = next(
        item
        for item in restarted2.reconcile_recovered_metadata(
            recovered_tasks2, recovered_plans2
        )
        if item.change_set_id == cs2.change_set_id
    )
    assert record2.recovery_classification == "stale_plan"


def test_committed_transaction_reconciles_applied_and_verified_without_execution(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _approved(change_sets, root)
    decision = change_sets.apply_change_set(
        change_set.change_set_id, workspace_root=root, actor="user"
    )
    assert decision.allowed
    restarted, recovered_tasks, recovered_plans, _store = _restart(app_data)
    record = next(
        item
        for item in restarted.reconcile_recovered_metadata(
            recovered_tasks, recovered_plans
        )
        if item.change_set_id == change_set.change_set_id
    )
    assert record.recovery_classification == "recovered_applied"
    assert record.state == "applied"
    assert record.application_status == "applied"
    assert record.transaction_id == decision.transaction_id
    assert restarted.get(change_set.change_set_id) is None

    live = change_sets.get(change_set.change_set_id)
    verify = change_sets.verify_change_set(
        change_set.change_set_id, workspace_root=root, actor="user"
    )
    assert verify.allowed and live is not None
    restarted2, recovered_tasks2, recovered_plans2, _store2 = _restart(app_data)
    record2 = next(
        item
        for item in restarted2.reconcile_recovered_metadata(
            recovered_tasks2, recovered_plans2
        )
        if item.change_set_id == change_set.change_set_id
    )
    assert record2.recovery_classification == "recovered_completed"
    assert record2.state == "verified"
    assert record2.verification_status == "verified"


def test_applied_or_verified_metadata_without_transaction_evidence_is_manual(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _create(change_sets, root)
    change_sets._change_sets[change_set.change_set_id].state = ChangeSetState.APPLIED
    change_sets._persist_metadata_locked()
    restarted, recovered_tasks, recovered_plans, _store = _restart(app_data)
    record = next(
        item
        for item in restarted.reconcile_recovered_metadata(
            recovered_tasks, recovered_plans
        )
        if item.change_set_id == change_set.change_set_id
    )
    assert record.recovery_classification == "manual_recovery_required"
    assert "without matching committed transaction evidence" in record.user_action


def test_interrupted_partial_and_manual_transactions_are_classified(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _create(change_sets, root)
    store = change_sets.transaction_engine.store
    tx = FileTransactionRecord(
        transaction_id="tx-incomplete",
        change_set_id=change_set.change_set_id,
        workspace_id=str(root.resolve()),
        workspace_root=str(root.resolve()),
        state="applying",
    )
    store.save_transaction(tx)
    restarted, recovered_tasks, recovered_plans, store2 = _restart(app_data)
    record = next(
        item
        for item in restarted.reconcile_recovered_metadata(
            recovered_tasks, recovered_plans
        )
        if item.change_set_id == change_set.change_set_id
    )
    assert record.recovery_classification == "transaction_incomplete"

    tx.state = "partial_failure"
    store2.save_transaction(tx)
    restarted2, recovered_tasks2, recovered_plans2, store3 = _restart(app_data)
    record2 = next(
        item
        for item in restarted2.reconcile_recovered_metadata(
            recovered_tasks2, recovered_plans2
        )
        if item.change_set_id == change_set.change_set_id
    )
    assert record2.recovery_classification == "rollback_required"

    tx.state = "manual_recovery_required"
    store3.save_transaction(tx)
    restarted3, recovered_tasks3, recovered_plans3, _store4 = _restart(app_data)
    record3 = next(
        item
        for item in restarted3.reconcile_recovered_metadata(
            recovered_tasks3, recovered_plans3
        )
        if item.change_set_id == change_set.change_set_id
    )
    assert record3.recovery_classification == "manual_recovery_required"


def test_invalidated_session_rejected_state_and_cross_workspace_are_classified(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    rejected = _create(change_sets, root)
    change_sets.reject(rejected.change_set_id, actor="user", reason="not wanted")
    pending = _create(change_sets, root)
    restarted, recovered_tasks, recovered_plans, _store = _restart(app_data)
    records = restarted.reconcile_recovered_metadata(
        recovered_tasks, recovered_plans, lambda _sid: False
    )
    pending_rec = next(
        item for item in records if item.change_set_id == pending.change_set_id
    )
    rejected_rec = next(
        item for item in records if item.change_set_id == rejected.change_set_id
    )
    assert pending_rec.recovery_classification == "session_invalidated"
    assert rejected_rec.state == "rejected"
    assert rejected_rec.recovery_classification == "needs_regeneration"

    other_root = tmp_path / "other"
    other_root.mkdir()
    (other_root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    task_other = recovered_tasks.create_task(
        task_id="task-other",
        workspace_root=other_root,
        title="Other",
        request_summary="Other",
    )
    record = restarted.get_recovered(pending.change_set_id)
    record.task_id = task_other.task_id
    record.workspace_id = str(root.resolve())
    record.workspace_root = str(root.resolve())
    restarted.reconcile_recovered_metadata(recovered_tasks, recovered_plans)
    assert record.recovery_classification == "stale_workspace"


def test_malformed_duplicate_unknown_version_and_traversal_records_do_not_block_tasks(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    good = _create(change_sets, root)
    store = ApplicationStore(app_data)
    persisted = store.get_workflow_section("coding_changesets")
    valid = persisted["change_sets"][0]
    traversal = json.loads(json.dumps(valid))
    traversal["change_set_id"] = "cs_bad_traversal"
    traversal["files"][0]["file_path"] = "../escape.py"
    bad = {
        "version": 1,
        "change_sets": [
            valid,
            valid,
            traversal,
            {"change_set_id": "bad", "workspace_root": str(root)},
            "not-a-record",
        ],
    }
    store.save_workflow_section("coding_changesets", bad)
    restarted, recovered_tasks, recovered_plans, _store = _restart(app_data)
    assert any("Duplicate persisted ChangeSet id" in issue for issue in restarted.recovery_issues)
    assert any("unsafe file path" in issue for issue in restarted.recovery_issues)
    assert any("rejected" in issue for issue in restarted.recovery_issues)
    assert good.change_set_id in {r.change_set_id for r in restarted.recovery_records()}
    recovery = CodingRecoveryService(recovered_tasks, recovered_plans, restarted)
    records = recovery.recover_on_startup()
    task_record = next(item for item in records if item.task_id == "task-059")
    assert task_record.classification is RecoveryClassification.WAITING_FOR_USER
    assert any(item.classification is RecoveryClassification.CORRUPT_RECORD for item in records)

    store.save_workflow_section(
        "coding_changesets", {"version": 99, "change_sets": [valid]}
    )
    restarted2, _tasks2, _plans2, _store2 = _restart(app_data)
    assert restarted2.recovery_records() == []
    assert any("version" in issue for issue in restarted2.recovery_issues)


def test_recovery_integrates_change_set_metadata_and_never_auto_resumes(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _approved(change_sets, root)
    restarted, recovered_tasks, recovered_plans, _store = _restart(app_data)
    recovery = CodingRecoveryService(
        recovered_tasks,
        recovered_plans,
        restarted,
        session_validator=lambda sid: sid == "sess-1",
    )
    before_state = recovered_tasks.get("task-059").state
    records = recovery.recover_on_startup()
    task_record = next(item for item in records if item.task_id == "task-059")
    assert task_record.change_set_id == change_set.change_set_id
    assert task_record.change_set_recovery
    assert task_record.change_set_recovery["requires_reapproval"] is True
    assert task_record.classification is RecoveryClassification.WAITING_FOR_USER
    assert recovered_tasks.get("task-059").state is before_state
    assert restarted.get(change_set.change_set_id) is None
    assert recovery.continuation_allowed("task-059")[0] is False
    assert recovery.resume_analysis("task-059", actor="user")[0] is False
    with pytest.raises(ProposalPermissionDenied):
        restarted.reconcile_recovered_metadata(
            recovered_tasks, recovered_plans, actor="model"
        )
    assert len(recovery.recovered_change_sets) == 1


def test_reconciliation_is_idempotent_and_does_not_force_release_locks(
    tmp_path: Path,
) -> None:
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _create(change_sets, root)
    coordinator = AgentCoordinator()
    target = str((root / "service.py").resolve())
    coordinator.lock_files("other-owner", [target], cwd=str(root))
    proposals2 = ChangeProposalService(
        coordinator=coordinator, application_root=app_data
    )
    restarted = ChangeSetService(proposals2)
    store = ApplicationStore(app_data)
    recovered_tasks = CodingTaskService(workflow_store=store)
    recovered_plans = CodingPlanService(workflow_store=store)
    first = [
        item.to_safe_dict()
        for item in restarted.reconcile_recovered_metadata(
            recovered_tasks, recovered_plans
        )
    ]
    second = [
        item.to_safe_dict()
        for item in restarted.reconcile_recovered_metadata(
            recovered_tasks, recovered_plans
        )
    ]
    # Ignore update timestamps only if a classification changed; here nothing changes.
    assert first == second
    assert coordinator.lock_owner(target, cwd=str(root)) == "other-owner"
    assert change_set.change_set_id in {item["change_set_id"] for item in first}
    assert first[0]["recovery_classification"] == "manual_recovery_required"
    assert "force-unlock" in first[0]["user_action"]


def test_persistence_failure_is_visible_and_runtime_still_bounded(
    tmp_path: Path, monkeypatch
) -> None:
    from aura.core.change_proposals import ProposalError

    root, app_data, tasks, plans, change_sets = _setup(tmp_path)

    def _fail(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(
        change_sets.transaction_engine.store, "save_workflow_section", _fail
    )
    with pytest.raises(ProposalError):
        _create(change_sets, root)
    assert change_sets.persistence_error
    assert "disk full" in change_sets.persistence_error
    assert change_sets.list_all() == []

    root2, _app_data2, _tasks2, _plans2, cs2 = _setup(tmp_path / "approve")
    reviewed = _create(cs2, root2)
    cs2.review_all(reviewed.change_set_id, actor="user", workspace_root=root2)
    monkeypatch.setattr(
        cs2.transaction_engine.store, "save_workflow_section", _fail
    )
    with pytest.raises(ProposalError):
        cs2.approve(reviewed.change_set_id, actor="user", workspace_root=root2)
    after = cs2.get(reviewed.change_set_id)
    assert after.state is ChangeSetState.REVIEWED
    assert after.approval_status == "not_approved"
