"""Stage 06.1 controlled change proposal lifecycle and approval boundary."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from aura.core.agent_capabilities import (
    AgentCapability,
    AgentPermissionModel,
    CapabilityState,
)
from aura.core.change_proposals import (
    ApplicationBoundary,
    ChangeProposalService,
    InvalidProposalTransition,
    ProposalConflictError,
    ProposalExpiredError,
    ProposalPathError,
    ProposalPermissionDenied,
    ProposalState,
    ProtectedFileError,
    StaleProposalError,
    WorkspaceMismatchError,
)
from aura.services.agent_coordinator import AgentCoordinator


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _workspace(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "project"
    root.mkdir()
    target = root / "calc.py"
    target.write_text("def average(values):\n    return sum(values) / len(values) - 1\n", encoding="utf-8")
    return root, target


def _service(**kwargs) -> ChangeProposalService:
    return ChangeProposalService(**kwargs)


def _create(service: ChangeProposalService, root: Path, target: Path, *, ttl: float = 60.0):
    return service.create_proposal(
        root,
        target.relative_to(root).as_posix(),
        target.read_text(encoding="utf-8"),
        "def average(values):\n    return sum(values) / len(values)\n",
        summary="Remove the erroneous minus one",
        instruction="Fix the average function",
        task_id="task-1",
        ttl_seconds=ttl,
    )


def test_default_permission_model_separates_every_capability() -> None:
    model = AgentPermissionModel()
    assert model.state_for(AgentCapability.READ_WORKSPACE) is CapabilityState.ALLOWED
    assert model.state_for(AgentCapability.INSPECT_PROJECT_METADATA) is CapabilityState.ALLOWED
    assert model.state_for(AgentCapability.SEARCH_WORKSPACE) is CapabilityState.ALLOWED
    assert model.state_for(AgentCapability.PROPOSE_CHANGE) is CapabilityState.ALLOWED
    assert model.state_for(AgentCapability.REVIEW_CHANGE) is CapabilityState.ALLOWED
    assert model.state_for(AgentCapability.APPROVE_CHANGE) is CapabilityState.REQUIRES_USER_ACTION
    assert model.state_for(AgentCapability.APPLY_APPROVED_CHANGE) is CapabilityState.DENIED_UNTIL_APPROVAL
    assert model.state_for(AgentCapability.VERIFY_CHANGE) is CapabilityState.ALLOWED_AFTER_APPROVED_APPLICATION
    assert model.can_execute(AgentCapability.APPROVE_CHANGE, actor="model", proposal_state="reviewed") is False
    assert model.can_execute(AgentCapability.APPROVE_CHANGE, actor="user", proposal_state="reviewed") is True
    assert model.can_execute(AgentCapability.APPROVE_CHANGE, actor="user", proposal_state="ready_for_review") is False
    assert model.can_execute(AgentCapability.APPLY_APPROVED_CHANGE, actor="model", proposal_state="approved") is False
    assert model.can_execute(AgentCapability.APPLY_APPROVED_CHANGE, actor="user", proposal_state="reviewed") is False
    assert model.can_execute(AgentCapability.VERIFY_CHANGE, actor="user", proposal_state="approved") is False
    assert model.can_execute(AgentCapability.VERIFY_CHANGE, actor="user", proposal_state="applied") is True


def test_proposal_model_captures_metadata_and_does_not_write(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    before = _sha(target)
    service = _service()
    proposal = _create(service, root, target)
    assert proposal.proposal_id.startswith("prop_")
    assert proposal.workspace_id == str(root.resolve())
    assert proposal.file_path == "calc.py"
    assert proposal.original_hash == hashlib.sha256(
        target.read_text(encoding="utf-8").encode("utf-8")
    ).hexdigest()
    assert proposal.original_content != proposal.proposed_content
    assert proposal.summary == "Remove the erroneous minus one"
    assert proposal.changed_ranges
    assert proposal.state is ProposalState.READY_FOR_REVIEW
    assert proposal.review_status == "pending"
    assert proposal.approval_status == "not_approved"
    assert proposal.application_status == "not_applied"
    assert proposal.verification_status == "not_verified"
    assert _sha(target) == before
    assert "proposed_content" not in proposal.to_safe_dict()
    safe = proposal.to_safe_dict()
    assert "minus one" in safe["summary"]


def test_lifecycle_cannot_skip_review_or_approval(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    service = _service()
    proposal = _create(service, root, target)
    with pytest.raises(InvalidProposalTransition):
        service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    with pytest.raises(ProposalPermissionDenied):
        service.approve(proposal.proposal_id, actor="model", workspace_root=root)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    assert service.get(proposal.proposal_id).state is ProposalState.REVIEWED
    with pytest.raises(ProposalPermissionDenied):
        service.approve(proposal.proposal_id, actor="model", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    approved = service.get(proposal.proposal_id)
    assert approved.state is ProposalState.APPROVED
    assert approved.approval_status == "approved"
    with pytest.raises(InvalidProposalTransition):
        service.approve(proposal.proposal_id, actor="user", workspace_root=root)


def test_reject_terminal_state_and_audit(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    service = _service()
    proposal = _create(service, root, target)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.reject(proposal.proposal_id, actor="user", reason="not wanted")
    rejected = service.get(proposal.proposal_id)
    assert rejected.state is ProposalState.REJECTED
    with pytest.raises(InvalidProposalTransition):
        service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    events = [event["event"] for event in service.audit_events]
    assert "proposal_created" in events
    assert "proposal_reviewed" in events
    assert "proposal_rejected" in events
    assert all("def average" not in str(event) for event in service.audit_events)


def test_stale_file_invalidates_proposal(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    service = _service()
    proposal = _create(service, root, target)
    target.write_text("def average(values):\n    return 0\n", encoding="utf-8")
    with pytest.raises(StaleProposalError):
        service.review(proposal.proposal_id, actor="user", workspace_root=root)
    assert proposal.state is ProposalState.INVALIDATED
    assert "changed" in proposal.invalidation_reason
    assert "proposal_invalidated" in [e["event"] for e in service.audit_events]


def test_expired_proposal_is_rejected(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    now = [1000.0]
    service = _service(clock=lambda: now[0])
    proposal = _create(service, root, target, ttl=5.0)
    now[0] = 1010.0
    with pytest.raises(ProposalExpiredError):
        service.review(proposal.proposal_id, actor="user", workspace_root=root)
    assert proposal.state is ProposalState.EXPIRED
    assert "proposal_expired" in [e["event"] for e in service.audit_events]


def test_workspace_identity_mismatch_invalidates(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    service = _service()
    proposal = _create(service, root, target)
    with pytest.raises(WorkspaceMismatchError):
        service.review(proposal.proposal_id, actor="user", workspace_root=other)
    assert proposal.state is ProposalState.INVALIDATED


def test_path_traversal_absolute_and_protected_targets_rejected(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    (root / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    service = _service()
    with pytest.raises(ProposalPathError):
        service.create_proposal(root, "../outside.py", "x", "x = 1\n")
    with pytest.raises(ProposalPathError):
        service.create_proposal(root, str(outside), "x", "x = 1\n")
    with pytest.raises(ProtectedFileError):
        service.create_proposal(root, ".env", "API_KEY=secret\n", "API_KEY=\n")
    assert _sha(target) == hashlib.sha256(target.read_bytes()).hexdigest()


def test_concurrent_proposals_same_file_are_blocked(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    coordinator = AgentCoordinator()
    service = _service(coordinator=coordinator)
    first = _create(service, root, target)
    with pytest.raises(ProposalConflictError):
        _create(service, root, target)
    service.reject(first.proposal_id, actor="user")
    second = _create(service, root, target)
    assert second.proposal_id != first.proposal_id


def test_application_boundary_requires_explicit_approval_and_apply(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    before = _sha(target)
    service = _service(application_root=tmp_path / "appdata")
    proposal = _create(service, root, target)
    boundary = service.application_boundary
    assert isinstance(boundary, ApplicationBoundary)
    decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is False
    assert decision.wrote_file is False
    assert "not approved" in decision.reason
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    decision = boundary.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is False
    assert "not approved" in decision.reason
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    assert _sha(target) == before
    decision = boundary.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is True
    assert decision.wrote_file is True
    assert target.read_text(encoding="utf-8") == (
        "def average(values):\n    return sum(values) / len(values)\n"
    )
    duplicate = boundary.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert duplicate.allowed is False
    assert "duplicate" in duplicate.reason
    events = [e["event"] for e in service.audit_events]
    assert "application_boundary_requested" in events
    assert "application_requested" in events
    assert "application_succeeded" in events
    assert service.get(proposal.proposal_id).state is ProposalState.APPLIED


def test_application_boundary_rejects_model_actor_and_closed_service(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    service = _service()
    proposal = _create(service, root, target)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    model_decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="model"
    )
    assert model_decision.allowed is False
    service.close()
    closed_decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert closed_decision.allowed is False
    assert "closed" in closed_decision.reason


def test_previous_approval_does_not_authorize_other_proposals(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    second = root / "second.py"
    second.write_text("value = 1\n", encoding="utf-8")
    service = _service()
    first = _create(service, root, target)
    service.review(first.proposal_id, actor="user", workspace_root=root)
    service.approve(first.proposal_id, actor="user", workspace_root=root)
    other = service.create_proposal(
        root,
        "second.py",
        "value = 1\n",
        "value = 2\n",
        summary="Change second",
        ttl_seconds=60.0,
    )
    assert other.state is ProposalState.READY_FOR_REVIEW
    assert other.approval_status == "not_approved"
    with pytest.raises(InvalidProposalTransition):
        service.approve(other.proposal_id, actor="user", workspace_root=root)


def test_application_boundary_rejects_rejected_and_invalidated(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    service = _service()
    rejected = _create(service, root, target)
    service.reject(rejected.proposal_id, actor="user")
    decision = service.request_application(
        rejected.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is False
    assert "not approved" in decision.reason

    other_root = tmp_path / "other-project"
    other_root.mkdir()
    other = other_root / "file.py"
    other.write_text("x = 1\n", encoding="utf-8")
    invalidated = service.create_proposal(
        other_root,
        "file.py",
        "x = 1\n",
        "x = 2\n",
        summary="Change x",
        ttl_seconds=60.0,
    )
    other.write_text("x = 3\n", encoding="utf-8")
    ok, reason = service.validate_current(invalidated.proposal_id)
    assert ok is False
    assert "changed" in reason
    decision = service.request_application(
        invalidated.proposal_id, workspace_root=other_root, actor="user"
    )
    assert decision.allowed is False
    assert decision.wrote_file is False
    assert other.read_text(encoding="utf-8") == "x = 3\n"
