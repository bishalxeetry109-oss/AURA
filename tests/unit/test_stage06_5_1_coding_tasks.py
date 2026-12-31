"""Stage 06.5.1 controlled coding-task lifecycle and execution foundation."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from aura.core.change_proposals import ChangeProposalService, ProposalPermissionDenied
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.core.coding_tasks import (
    CodingTaskService,
    CodingTaskState,
    CodingTaskWorkspaceMismatch,
    DuplicateCodingTaskChangeSet,
    InvalidCodingTaskTransition,
)
from aura.core.kilo_change_proposals import (
    ProposalProvenanceError,
    ProposalResponseProvenance,
    create_change_set_from_response,
    response_digest,
    validate_proposal_provenance,
)
from aura.services.agent_coordinator import AgentCoordinator


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _setup(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (root / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    tasks = CodingTaskService()
    return root, change_sets, tasks


def _response(root: Path) -> str:
    files = []
    for name, proposed in (
        ("service.py", "def run():\n    return 2\n"),
        ("models.py", "VALUE = 2\n"),
    ):
        files.append(
            {
                "path": name,
                "explanation": f"Update {name}",
                "operation": "replace",
                "proposed_content": proposed,
            }
        )
    payload = {
        "type": "kali_change_proposal",
        "version": 1,
        "summary": "Controlled coding task change",
        "rationale": "Keep service and model coherent",
        "task_id": "coding-task-1",
        "files": files,
    }
    return "```kali-change-proposal\n" + json.dumps(payload) + "\n```"


def _advance_to_review(tasks: CodingTaskService, task_id: str, root: Path) -> None:
    for state in (
        CodingTaskState.QUEUED,
        CodingTaskState.INSPECTING,
        CodingTaskState.PLANNING,
        CodingTaskState.GENERATING_CHANGES,
        CodingTaskState.VALIDATING_PROPOSAL,
        CodingTaskState.WAITING_FOR_REVIEW,
    ):
        tasks.transition(task_id, state, workspace_root=root)


def test_task_creation_stable_identity_and_validated_transitions(tmp_path: Path) -> None:
    root, _change_sets, tasks = _setup(tmp_path)
    task = tasks.create_task(
        task_id="coding-task-1",
        workspace_root=root,
        conversation_id="conv-1",
        session_id="sess-1",
        title="Update service",
        request_summary="Return two",
    )
    assert task.task_id == "coding-task-1"
    assert task.workspace_root == str(root.resolve())
    assert task.conversation_id == "conv-1"
    assert task.session_id == "sess-1"
    assert task.state is CodingTaskState.CREATED
    assert tasks.create_task(task_id="coding-task-1", workspace_root=root) is task
    with pytest.raises(CodingTaskWorkspaceMismatch):
        tasks.create_task(task_id="coding-task-1", workspace_root=tmp_path / "other")
    tasks.transition(task.task_id, CodingTaskState.QUEUED, workspace_root=root)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING, workspace_root=root)
    assert task.state is CodingTaskState.INSPECTING
    with pytest.raises(InvalidCodingTaskTransition):
        tasks.transition(task.task_id, CodingTaskState.COMPLETED)
    with pytest.raises(CodingTaskWorkspaceMismatch):
        tasks.transition(
            task.task_id,
            CodingTaskState.PLANNING,
            workspace_root=tmp_path / "other",
        )
    canceled = tasks.cancel(task.task_id, "user cancelled")
    assert canceled.state is CodingTaskState.CANCELLED
    assert tasks.cancel(task.task_id).state is CodingTaskState.CANCELLED


def test_proposal_provenance_and_task_workspace_association(tmp_path: Path) -> None:
    root, change_sets, tasks = _setup(tmp_path)
    task = tasks.create_task(
        task_id="coding-task-1",
        workspace_root=root,
        conversation_id="conv-1",
        session_id="sess-1",
        title="Update service",
        request_summary="Return two",
    )
    text = _response(root)
    provenance = ProposalResponseProvenance(
        session_id="sess-1",
        task_id="coding-task-1",
        workspace_root=str(root),
        conversation_id="conv-1",
        response_sha256=response_digest(text),
    )
    validate_proposal_provenance(
        provenance,
        expected_session_id="sess-1",
        expected_task_id="coding-task-1",
        expected_workspace=str(root),
        response_text=text,
    )
    with pytest.raises(ProposalProvenanceError):
        validate_proposal_provenance(
            provenance,
            expected_task_id="another-task",
            expected_workspace=str(root),
            response_text=text,
        )
    _advance_to_review(tasks, task.task_id, root)
    change_set = create_change_set_from_response(
        text, change_sets, root, task_id=task.task_id
    )
    assert change_set is not None
    assert change_set.task_id == task.task_id
    assert [item.file_path for item in change_set.files] == ["service.py", "models.py"]
    linked = tasks.link_change_set(
        task.task_id,
        change_set.change_set_id,
        workspace_root=root,
        change_set_workspace=change_set.workspace_root,
    )
    assert linked.state is CodingTaskState.WAITING_FOR_REVIEW
    assert linked.change_set_id == change_set.change_set_id
    assert (
        tasks.link_change_set(
            task.task_id,
            change_set.change_set_id,
            workspace_root=root,
        )
        is linked
    )
    with pytest.raises(DuplicateCodingTaskChangeSet):
        tasks.link_change_set(task.task_id, "cs_other", workspace_root=root)
    with pytest.raises(CodingTaskWorkspaceMismatch):
        tasks.link_change_set(
            task.task_id,
            "cs_other_2",
            workspace_root=root,
            change_set_workspace=tmp_path / "other",
        )


def test_user_only_approval_apply_verify_rollback_and_task_sync(tmp_path: Path) -> None:
    root, change_sets, tasks = _setup(tmp_path)
    originals = {name: _sha(root / name) for name in ("service.py", "models.py")}
    task = tasks.create_task(
        task_id="coding-task-1",
        workspace_root=root,
        conversation_id="conv-1",
        session_id="sess-1",
        title="Update service",
        request_summary="Return two",
    )
    _advance_to_review(tasks, task.task_id, root)
    change_set = create_change_set_from_response(
        _response(root), change_sets, root, task_id=task.task_id
    )
    assert change_set is not None
    tasks.link_change_set(task.task_id, change_set.change_set_id, workspace_root=root)
    change_sets.review_all(change_set.change_set_id, workspace_root=root)
    tasks.sync_from_change_set(change_set)
    assert task.state is CodingTaskState.WAITING_FOR_APPROVAL
    with pytest.raises(ProposalPermissionDenied):
        change_sets.approve(
            change_set.change_set_id, actor="model", workspace_root=root
        )
    change_sets.approve(change_set.change_set_id, workspace_root=root)
    denied = change_sets.apply_change_set(
        change_set.change_set_id, workspace_root=root, actor="model"
    )
    assert denied.allowed is False
    assert {name: _sha(root / name) for name in originals} == originals
    applied = change_sets.apply_change_set(
        change_set.change_set_id, workspace_root=root
    )
    assert applied.allowed is True
    tasks.sync_from_change_set(change_set)
    assert task.state is CodingTaskState.VERIFYING
    denied_verify = change_sets.verify_change_set(
        change_set.change_set_id, workspace_root=root, actor="model"
    )
    assert denied_verify.allowed is False
    verified = change_sets.verify_change_set(
        change_set.change_set_id, workspace_root=root
    )
    assert verified.allowed is True
    tasks.sync_from_change_set(change_set)
    assert task.state is CodingTaskState.COMPLETED
    rolled_back = change_sets.rollback_change_set(
        change_set.change_set_id, workspace_root=root
    )
    assert rolled_back.allowed is True
    for name, digest in originals.items():
        assert _sha(root / name) == digest
    assert change_set.state is ChangeSetState.ROLLED_BACK


def test_workspace_switch_and_original_hash_change_block_application(
    tmp_path: Path,
) -> None:
    root, change_sets, tasks = _setup(tmp_path)
    task = tasks.create_task(task_id="task-a", workspace_root=root)
    _advance_to_review(tasks, task.task_id, root)
    change_set = create_change_set_from_response(
        _response(root), change_sets, root, task_id=task.task_id
    )
    assert change_set is not None
    tasks.link_change_set(task.task_id, change_set.change_set_id, workspace_root=root)
    change_sets.review_all(change_set.change_set_id, workspace_root=root)
    change_sets.approve(change_set.change_set_id, workspace_root=root)
    other = tmp_path / "other"
    other.mkdir()
    assert tasks.invalidate_workspace_change(other) == 1
    assert task.state is CodingTaskState.CANCELLED
    denied_switch = change_sets.apply_change_set(
        change_set.change_set_id, workspace_root=other
    )
    assert denied_switch.allowed is False
    # A freshly approved change set still rejects a locally edited target.
    root2, change_sets2, tasks2 = _setup(tmp_path / "second-case")
    task2 = tasks2.create_task(task_id="task-b", workspace_root=root2)
    _advance_to_review(tasks2, task2.task_id, root2)
    change_set2 = create_change_set_from_response(
        _response(root2), change_sets2, root2, task_id=task2.task_id
    )
    assert change_set2 is not None
    tasks2.link_change_set(task2.task_id, change_set2.change_set_id, workspace_root=root2)
    change_sets2.review_all(change_set2.change_set_id, workspace_root=root2)
    change_sets2.approve(change_set2.change_set_id, workspace_root=root2)
    (root2 / "service.py").write_text("def run():\n    return 99\n", encoding="utf-8")
    denied_stale = change_sets2.apply_change_set(
        change_set2.change_set_id, workspace_root=root2
    )
    assert denied_stale.allowed is False
    assert change_set2.state is ChangeSetState.INVALIDATED


def test_coding_agent_capability_matrix_separates_model_and_user_authority() -> None:
    from aura.core.agent_capabilities import (
        AgentCapability,
        AgentPermissionModel,
        CapabilityState,
    )

    model = AgentPermissionModel()
    for capability in (
        AgentCapability.READ_WORKSPACE,
        AgentCapability.SEARCH_WORKSPACE,
        AgentCapability.ANALYZE_CODE,
        AgentCapability.PROPOSE_CHANGE,
        AgentCapability.REQUEST_USER_APPROVAL,
    ):
        assert model.state_for(capability) is CapabilityState.ALLOWED
    assert model.state_for(AgentCapability.APPROVE_CHANGE) is CapabilityState.REQUIRES_USER_ACTION
    assert model.can_execute(
        AgentCapability.APPROVE_CHANGE, actor="model", proposal_state="reviewed"
    ) is False
    assert model.can_execute(
        AgentCapability.APPLY_APPROVED_CHANGE, actor="model", proposal_state="approved"
    ) is False
    assert model.can_execute(
        AgentCapability.APPROVE_CHANGE, actor="user", proposal_state="reviewed"
    ) is True
