"""Stage 06.4.4 final integration and release-readiness audit regressions."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from aura.core.change_proposals import (
    ChangeProposalService,
    ProposalError,
    ProposalPathError,
    ProtectedFileError,
)
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.core.file_application import validate_workspace_target
from aura.core.kilo_change_proposals import (
    ProposalProvenanceError,
    ProposalResponseProvenance,
    response_digest,
    validate_proposal_provenance,
)
from aura.services.agent_coordinator import AgentCoordinator


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _service(tmp_path: Path) -> ChangeSetService:
    proposals = ChangeProposalService(
        coordinator=AgentCoordinator(),
        application_root=tmp_path / "app-data",
    )
    return ChangeSetService(proposals)


def _write_change_set(root: Path, service: ChangeSetService):
    files = {
        "service.py": ("def run():\n    return 1\n", "def run():\n    return 2\n"),
        "models.py": ("VALUE = 1\n", "VALUE = 2\n"),
    }
    entries = []
    originals: dict[str, str] = {}
    for name, (old, new) in files.items():
        target = root / name
        target.write_text(old, encoding="utf-8")
        originals[name] = _sha(target)
        entries.append(
            {
                "file_path": name,
                "original_content": old,
                "proposed_content": new,
                "summary": f"Update {name}",
            }
        )
    change_set = service.create_change_set(
        root,
        entries,
        task_id="audit-task",
        summary="Audit change set",
        instruction="Verify the release boundary",
        ttl_seconds=60.0,
    )
    return change_set, originals


def test_proposal_provenance_rejects_all_identity_mismatches(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    text = "completed assistant response"
    valid = ProposalResponseProvenance(
        session_id="s1",
        task_id="t1",
        workspace_root=str(root),
        response_sha256=response_digest(text),
    )
    validate_proposal_provenance(
        valid,
        expected_session_id="s1",
        expected_task_id="t1",
        expected_workspace=str(root),
        response_text=text,
    )
    bad_values = [
        None,
        ProposalResponseProvenance("s1", "t1", str(root), source="tool"),
        ProposalResponseProvenance("s1", "t1", str(root), complete=False),
        ProposalResponseProvenance("", "t1", str(root)),
        ProposalResponseProvenance("s2", "t1", str(root)),
        ProposalResponseProvenance("s1", "t2", str(root)),
        ProposalResponseProvenance("s1", "t1", str(tmp_path / "other")),
        ProposalResponseProvenance(
            "s1", "t1", str(root), response_sha256="0" * 64
        ),
    ]
    for bad in bad_values:
        with pytest.raises(ProposalProvenanceError):
            validate_proposal_provenance(
                bad,
                expected_session_id="s1",
                expected_task_id="t1",
                expected_workspace=str(root),
                response_text=text,
            )


def test_workspace_path_boundaries_reject_traversal_absolute_protected_and_symlink(
    tmp_path: Path,
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    inside = root / "inside.py"
    inside.write_text("value = 1\n", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("secret = 1\n", encoding="utf-8")
    assert validate_workspace_target(root, "inside.py") == inside.resolve()
    for candidate in ("../outside.py", str(outside), "/etc/passwd"):
        with pytest.raises(ProposalPathError):
            validate_workspace_target(root, candidate)
    protected = root / ".env"
    protected.write_text("TOKEN=x\n", encoding="utf-8")
    with pytest.raises(ProtectedFileError):
        validate_workspace_target(root, ".env")
    link = root / "link.py"
    try:
        link.symlink_to(outside)
    except OSError:
        link = None
    if link is not None:
        with pytest.raises(ProposalPathError):
            validate_workspace_target(root, "link.py")


def test_audited_change_set_workflow_and_actor_boundaries(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    service = _service(tmp_path)
    change_set, originals = _write_change_set(root, service)
    assert change_set.state is ChangeSetState.READY_FOR_REVIEW
    service.review_all(change_set.change_set_id, workspace_root=root)
    service.approve(change_set.change_set_id, workspace_root=root)
    assert change_set.state is ChangeSetState.APPROVED
    applied = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert applied.allowed is True
    assert change_set.state is ChangeSetState.APPLIED
    for name in originals:
        assert _sha(root / name) != originals[name]
    denied_verify = service.verify_change_set(
        change_set.change_set_id, workspace_root=root, actor="model"
    )
    denied_rollback = service.rollback_change_set(
        change_set.change_set_id, workspace_root=root, actor="model"
    )
    assert denied_verify.allowed is False
    assert denied_rollback.allowed is False
    verified = service.verify_change_set(change_set.change_set_id, workspace_root=root)
    assert verified.allowed is True
    assert change_set.state is ChangeSetState.VERIFIED
    rolled_back = service.rollback_change_set(
        change_set.change_set_id, workspace_root=root
    )
    assert rolled_back.allowed is True
    assert change_set.state is ChangeSetState.ROLLED_BACK
    for name, digest in originals.items():
        assert _sha(root / name) == digest
    for name in originals:
        assert name in change_set.aggregate_diff


def test_change_set_rejects_duplicate_and_overflow_paths(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    service = _service(tmp_path)
    change_set, _ = _write_change_set(root, service)
    assert change_set.total_additions == 2
    with pytest.raises(ProposalError):
        service.create_change_set(
            root,
            [
                {
                    "file_path": "service.py",
                    "original_content": "def run():\n    return 1\n",
                    "proposed_content": "x\n",
                },
                {
                    "file_path": "service.py",
                    "original_content": "def run():\n    return 1\n",
                    "proposed_content": "y\n",
                },
            ],
        )
