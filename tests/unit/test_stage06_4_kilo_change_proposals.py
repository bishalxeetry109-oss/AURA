"""Stage 06.4 structured Kilo proposal contract and change-set integration."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from aura.ai.agent_response import inspect_assistant_response
from aura.core.change_proposals import (
    ChangeProposalService,
    ProposalError,
    ProposalPermissionDenied,
)
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.core.kilo_change_proposals import (
    ChangeProposalContractError,
    create_change_set_from_response,
    extract_proposal_payload,
    parse_proposal_response,
)
from aura.services.agent_coordinator import AgentCoordinator


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")).hexdigest()


def _workspace(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (root / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_set_service = ChangeSetService(proposal_service)
    return root, change_set_service


def _payload(root: Path, *, include_hashes: bool = False) -> dict:
    service_text = (root / "service.py").read_text(encoding="utf-8")
    models_text = (root / "models.py").read_text(encoding="utf-8")
    files = [
        {
            "path": "service.py",
            "explanation": "Return two from run",
            "operation": "replace",
            "proposed_content": "def run():\n    return 2\n",
        },
        {
            "path": "models.py",
            "explanation": "Bump the model value",
            "operation": "replace",
            "proposed_content": "VALUE = 2\n",
        },
    ]
    if include_hashes:
        files[0]["expected_original_hash"] = _sha_text(service_text)
        files[0]["proposed_hash"] = _sha_text("def run():\n    return 2\n")
        files[1]["expected_original_hash"] = _sha_text(models_text)
    return {
        "type": "kali_change_proposal",
        "version": 1,
        "summary": "Update service and model behavior",
        "rationale": "Keep the feature coherent",
        "task_id": "task-064",
        "verification_suggestions": ["Run targeted tests"],
        "files": files,
    }


def _fence(payload: dict) -> str:
    return "Here is the proposal.\n\n```kali-change-proposal\n" + json.dumps(payload) + "\n```\n"


def test_structured_response_parsed_with_local_hashes_and_change_set_created(
    tmp_path: Path,
) -> None:
    root, service = _workspace(tmp_path)
    payload = _payload(root, include_hashes=True)
    parsed = parse_proposal_response(_fence(payload), root)
    assert parsed is not None
    assert parsed.summary == "Update service and model behavior"
    assert parsed.task_id == "task-064"
    assert parsed.verification_suggestions == ["Run targeted tests"]
    assert [item.path for item in parsed.files] == ["service.py", "models.py"]
    assert parsed.files[0].original_hash == _sha_text("def run():\n    return 1\n")
    assert parsed.files[0].proposed_hash == _sha_text("def run():\n    return 2\n")
    change_set = create_change_set_from_response(_fence(payload), service, root)
    assert change_set is not None
    assert change_set.state is ChangeSetState.READY_FOR_REVIEW
    assert [item.file_path for item in change_set.files] == ["service.py", "models.py"]
    assert change_set.verification_suggestions == ["Run targeted tests"]
    assert change_set.task_id == "task-064"
    assert change_set.total_additions == 2
    assert change_set.total_deletions == 2


def test_ordinary_prose_and_tool_call_json_are_not_proposals(tmp_path: Path) -> None:
    root, _service = _workspace(tmp_path)
    assert extract_proposal_payload("A normal assistant answer with suggestions.") is None
    raw_tool = json.dumps(
        {"name": "write_file", "arguments": {"path": "service.py", "content": "changed"}}
    )
    assert extract_proposal_payload(raw_tool) is None
    assert parse_proposal_response(raw_tool, root) is None
    issues = inspect_assistant_response(raw_tool)
    assert any(issue.kind == "malformed_tool_call" for issue in issues)
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload.pop("summary"),
        lambda payload: payload.pop("files"),
        lambda payload: payload.update({"type": "other"}),
        lambda payload: payload.update({"version": 99}),
        lambda payload: payload.update({"files": "not a list"}),
        lambda payload: payload["files"][0].update({"operation": "delete"}),
        lambda payload: payload["files"][0].pop("proposed_content"),
        lambda payload: payload["files"][0].update({"proposed_content": "bad\x00binary"}),
        lambda payload: payload.update({"verification_suggestions": "run tests"}),
    ],
)
def test_invalid_structured_payloads_are_rejected(tmp_path: Path, mutate) -> None:
    root, service = _workspace(tmp_path)
    payload = _payload(root)
    mutate(payload)
    with pytest.raises(ChangeProposalContractError):
        create_change_set_from_response(
            "```kali-change-proposal\n" + json.dumps(payload) + "\n```", service, root
        )
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"


def test_duplicate_outside_protected_and_stale_paths_are_rejected(tmp_path: Path) -> None:
    root, service = _workspace(tmp_path)
    payload = _payload(root)
    payload["files"].append(dict(payload["files"][0]))
    with pytest.raises(ChangeProposalContractError, match="Duplicate target path"):
        parse_proposal_response(_fence(payload), root)

    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    payload = _payload(root)
    payload["files"][0]["path"] = "../outside.py"
    with pytest.raises(ChangeProposalContractError):
        parse_proposal_response(_fence(payload), root)
    assert outside.read_text(encoding="utf-8") == "x = 1\n"

    (root / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
    payload = _payload(root)
    payload["files"][0]["path"] = ".env"
    payload["files"][0]["proposed_content"] = "API_KEY=\n"
    with pytest.raises(ChangeProposalContractError):
        parse_proposal_response(_fence(payload), root)

    payload = _payload(root)
    payload["files"][0]["expected_original_hash"] = "0" * 64
    with pytest.raises(ChangeProposalContractError, match="Stale proposal"):
        parse_proposal_response(_fence(payload), root)
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"


def test_oversized_response_and_ambiguous_payloads_are_rejected(tmp_path: Path) -> None:
    root, service = _workspace(tmp_path)
    payload = _payload(root)
    too_large = _fence(payload) + (" " * 2_000_100)
    with pytest.raises(ChangeProposalContractError, match="maximum proposal size"):
        create_change_set_from_response(too_large, service, root)
    ambiguous = _fence(payload) + "\n" + _fence(payload)
    with pytest.raises(ChangeProposalContractError, match="Ambiguous"):
        parse_proposal_response(ambiguous, root)


def test_proposal_cannot_unlock_model_or_bypass_approval(tmp_path: Path) -> None:
    root, service = _workspace(tmp_path)
    change_set = create_change_set_from_response(_fence(_payload(root)), service, root)
    assert change_set is not None
    before = (root / "service.py").read_bytes()
    service.review_all(change_set.change_set_id, workspace_root=root)
    with pytest.raises(ProposalPermissionDenied):
        service.approve(change_set.change_set_id, actor="model", workspace_root=root)
    assert (root / "service.py").read_bytes() == before
    service.approve(change_set.change_set_id, workspace_root=root)
    assert (root / "service.py").read_bytes() == before
    denied = service.apply_change_set(
        change_set.change_set_id, workspace_root=root, actor="model"
    )
    assert denied.allowed is False
    assert (root / "service.py").read_bytes() == before
    assert (root / "models.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def test_malformed_and_missing_target_proposals_are_rejected(tmp_path: Path) -> None:
    root, service = _workspace(tmp_path)
    malformed = "```kali-change-proposal\n{\"type\": \"kali_change_proposal\", \"summary\": }\n```"
    with pytest.raises(ChangeProposalContractError, match="Malformed"):
        parse_proposal_response(malformed, root)

    payload = _payload(root)
    (root / "service.py").unlink()
    with pytest.raises(ChangeProposalContractError, match="Target file is missing"):
        parse_proposal_response(_fence(payload), root)
    assert not (root / "service.py").exists()


def test_too_many_files_and_duplicate_active_proposal_are_rejected(tmp_path: Path) -> None:
    root, service = _workspace(tmp_path)
    payload = _payload(root)
    payload["files"] = [dict(payload["files"][0]) for _ in range(65)]
    with pytest.raises(ChangeProposalContractError, match="maximum file count"):
        parse_proposal_response(_fence(payload), root)

    first = create_change_set_from_response(_fence(_payload(root)), service, root)
    assert first is not None
    with pytest.raises(ProposalError, match="already owns"):
        create_change_set_from_response(_fence(_payload(root)), service, root)
    assert [item.change_set_id for item in service.list_all()] == [first.change_set_id]
    service.reject(first.change_set_id, actor="user", reason="release lock")
    second = create_change_set_from_response(_fence(_payload(root)), service, root)
    assert second is not None
    assert second.change_set_id != first.change_set_id
