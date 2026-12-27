"""New-file proposals: draft store, MCP tool, change set, apply and rollback."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.core.change_proposals import ChangeProposalService, ProposalError
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.core.kilo_change_proposals import validate_proposal_payload
from aura.core.proposal_drafts import (
    ProposalDraftError,
    build_proposal_envelope,
    load_drafts,
    propose_delete,
    propose_file,
)
from aura.integrations.proposal_tool_server import PROPOSAL_TOOL_NAMES, DraftContext, _call_tool
from aura.services.agent_coordinator import AgentCoordinator


def _service(tmp_path: Path) -> ChangeSetService:
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    return ChangeSetService(proposal_service)


def test_propose_file_creates_draft_without_touching_workspace(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    store = tmp_path / "drafts" / "proposal_drafts.json"
    draft = propose_file(store, root, "src/new_module.py", "VALUE = 1\n", summary="Add module")
    assert draft.operation == "create"
    assert draft.original_content == ""
    assert draft.proposed_content == "VALUE = 1\n"
    assert not (root / "src/new_module.py").exists()
    drafts = load_drafts(store, workspace_root=root)
    assert [item.file_path for item in drafts] == ["src/new_module.py"]


def test_propose_file_rejects_existing_absolute_escape_and_secret(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "exists.py").write_text("x = 1\n", encoding="utf-8")
    store = tmp_path / "drafts" / "proposal_drafts.json"
    with pytest.raises(ProposalDraftError):
        propose_file(store, root, "exists.py", "y = 2\n")
    with pytest.raises(ProposalDraftError):
        propose_file(store, root, "../escape.py", "y = 2\n")
    with pytest.raises(ProposalDraftError):
        propose_file(store, root, str(root / "abs.py"), "y = 2\n")
    with pytest.raises(ProposalDraftError):
        propose_file(store, root, ".env", "SECRET=1\n")


def test_proposal_server_exposes_and_dispatches_propose_file(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    store = tmp_path / "drafts" / "proposal_drafts.json"
    assert "ide_propose_file" in PROPOSAL_TOOL_NAMES
    ctx = DraftContext(root, str(store))
    text = _call_tool(
        ctx,
        "ide_propose_file",
        {"path": "pkg/new.py", "content": "VALUE = 3\n", "summary": "Add new"},
    )
    assert "Drafted new file pkg/new.py" in text
    assert not (root / "pkg" / "new.py").exists()
    assert load_drafts(store, workspace_root=root)[0].operation == "create"


def test_create_proposal_applies_verifies_and_rolls_back(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "app.py").write_text("x = 1\n", encoding="utf-8")
    store = tmp_path / "drafts" / "proposal_drafts.json"
    draft = propose_file(store, root, "pkg/created.py", "VALUE = 42\n")
    envelope = json.loads(build_proposal_envelope([draft], task_id="task-1"))
    assert envelope["files"][0]["operation"] == "create"
    validated = validate_proposal_payload(envelope, root)
    assert validated.files[0].operation == "create"
    assert validated.files[0].original_hash

    service = _service(tmp_path)
    change_set = service.create_change_set(
        root,
        validated.to_change_set_entries(),
        task_id="task-1",
        summary="Add module",
        instruction="Create a new module",
    )
    assert change_set.files[0].operation == "create"
    assert change_set.files[0].original_content == ""
    service.review_all(change_set.change_set_id, workspace_root=root)
    service.approve(change_set.change_set_id, workspace_root=root)
    decision = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert decision.allowed is True, decision
    created = root / "pkg" / "created.py"
    assert created.read_text(encoding="utf-8") == "VALUE = 42\n"
    verify_decision = service.verify_change_set(change_set.change_set_id, workspace_root=root)
    assert verify_decision.allowed is True, verify_decision
    rollback_decision = service.rollback_change_set(change_set.change_set_id, workspace_root=root)
    assert rollback_decision.allowed is True, rollback_decision
    assert not created.exists()
    assert change_set.state is ChangeSetState.ROLLED_BACK


def test_create_change_set_rejects_a_file_that_already_exists(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "taken.py").write_text("old = 1\n", encoding="utf-8")
    service = _service(tmp_path)
    with pytest.raises(ProposalError):
        service.create_change_set(
            root,
            [
                {
                    "file_path": "taken.py",
                    "original_content": "",
                    "proposed_content": "new = 2\n",
                    "operation": "create",
                }
            ],
        )


def test_propose_delete_dispatch_and_full_apply_rollback(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "old.py").write_text("LEGACY = 1\n", encoding="utf-8")
    store = tmp_path / "drafts" / "proposal_drafts.json"
    ctx = DraftContext(root, str(store))
    assert "ide_propose_delete" in PROPOSAL_TOOL_NAMES
    text = _call_tool(ctx, "ide_propose_delete", {"path": "old.py", "summary": "Remove old"})
    assert "Drafted deletion of old.py" in text
    assert (root / "old.py").exists()
    draft = load_drafts(store, workspace_root=root)[0]
    assert draft.operation == "delete" and draft.proposed_content == ""
    envelope = json.loads(build_proposal_envelope([draft], task_id="task-del"))
    validated = validate_proposal_payload(envelope, root)
    assert validated.files[0].operation == "delete"
    service = _service(tmp_path)
    change_set = service.create_change_set(
        root, validated.to_change_set_entries(), summary="Delete old", instruction="Remove old"
    )
    service.review_all(change_set.change_set_id, workspace_root=root)
    service.approve(change_set.change_set_id, workspace_root=root)
    decision = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert decision.allowed is True, decision
    assert not (root / "old.py").exists()
    verify_decision = service.verify_change_set(change_set.change_set_id, workspace_root=root)
    assert verify_decision.allowed is True, verify_decision
    rollback_decision = service.rollback_change_set(change_set.change_set_id, workspace_root=root)
    assert rollback_decision.allowed is True, rollback_decision
    assert (root / "old.py").read_text(encoding="utf-8") == "LEGACY = 1\n"


def test_propose_delete_rejects_missing_and_secret_files(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    store = tmp_path / "drafts" / "proposal_drafts.json"
    with pytest.raises(ProposalDraftError):
        propose_delete(store, root, "missing.py")
    with pytest.raises(ProposalDraftError):
        propose_delete(store, root, ".env")
