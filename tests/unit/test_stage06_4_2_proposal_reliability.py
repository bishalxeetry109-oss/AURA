"""Stage 06.4.2 proposal provenance, format hardening and retry safety."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.kilo_change_proposals import (
    ChangeProposalFormatError,
    ProposalProvenanceError,
    ProposalResponseProvenance,
    create_change_set_from_response,
    extract_proposal_payload,
    parse_proposal_response,
    response_digest,
    validate_proposal_provenance,
)
from aura.services.agent_coordinator import AgentCoordinator


def _workspace(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (root / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    service = ChangeSetService(
        ChangeProposalService(
            coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
        )
    )
    return root, service


def _payload(root: Path) -> dict:
    return {
        "type": "kali_change_proposal",
        "version": 1,
        "summary": "Update both files",
        "rationale": "Keep behavior aligned",
        "task_id": "model-task-id",
        "verification_suggestions": ["Run tests"],
        "files": [
            {
                "path": "service.py",
                "explanation": "Return two",
                "operation": "replace",
                "proposed_content": "def run():\n    return 2\n",
            },
            {
                "path": "models.py",
                "explanation": "Bump value",
                "operation": "replace",
                "proposed_content": "VALUE = 2\n",
            },
        ],
    }


def _fence(payload: dict) -> str:
    return "Here is the proposal.\n\n```kali-change-proposal\n" + json.dumps(payload) + "\n```"


def _provenance(root: Path, *, text: str = "", **overrides) -> ProposalResponseProvenance:
    values = {
        "session_id": "ses-unit",
        "task_id": "task-unit",
        "workspace_root": str(root),
        "conversation_id": "conv-unit",
        "response_sha256": response_digest(text) if text else "",
        "source": "completed_assistant",
        "complete": True,
    }
    values.update(overrides)
    return ProposalResponseProvenance(**values)


def test_completed_assistant_provenance_validates_identity_and_digest(tmp_path: Path) -> None:
    root, _service = _workspace(tmp_path)
    text = _fence(_payload(root))
    provenance = _provenance(root, text=text)
    validate_proposal_provenance(
        provenance,
        expected_session_id="ses-unit",
        expected_task_id="task-unit",
        expected_workspace=str(root),
        response_text=text,
    )
    validate_proposal_provenance(provenance, response_text=text)
    with pytest.raises(ProposalProvenanceError, match="different ACP session"):
        validate_proposal_provenance(provenance, expected_session_id="ses-other")
    with pytest.raises(ProposalProvenanceError, match="different user task"):
        validate_proposal_provenance(provenance, expected_task_id="task-other")
    with pytest.raises(ProposalProvenanceError, match="different workspace"):
        validate_proposal_provenance(provenance, expected_workspace=str(tmp_path / "other"))
    with pytest.raises(ProposalProvenanceError, match="does not match"):
        validate_proposal_provenance(provenance, response_text=text + " changed")


@pytest.mark.parametrize(
    "overrides",
    [
        {"complete": False},
        {"source": "partial_streaming"},
        {"source": "reasoning_event"},
        {"source": "tool_call_arguments"},
        {"source": "tool_result"},
        {"source": "historical_message"},
        {"source": "mcp_output"},
        {"session_id": ""},
        {"task_id": ""},
        {"workspace_root": ""},
    ],
)
def test_non_completed_or_non_assistant_sources_cannot_propose(
    tmp_path: Path, overrides: dict
) -> None:
    root, _service = _workspace(tmp_path)
    with pytest.raises(ProposalProvenanceError):
        validate_proposal_provenance(_provenance(root, **overrides))


def test_malformed_fences_invalid_json_and_version_types_are_rejected(tmp_path: Path) -> None:
    root, _service = _workspace(tmp_path)
    payload = _payload(root)
    cases = [
        "```kali-change-proposal\n" + json.dumps(payload),
        "```kali-change-proposal\n{not-json}\n```",
        "```kali-change-proposal\n"
        + json.dumps({**payload, "version": True})
        + "\n```",
        "```kali-change-proposal\n"
        + json.dumps({**payload, "version": 1.0})
        + "\n```",
        "```kali-change-proposal\n"
        + json.dumps(payload)
        + "\n```\n```kali-change-proposal\n"
        + json.dumps(payload)
        + "\n```",
    ]
    for text in cases:
        with pytest.raises(ChangeProposalFormatError):
            parse_proposal_response(text, root)


def test_bom_and_crlf_response_envelope_are_parsed_deterministically(tmp_path: Path) -> None:
    root, _service = _workspace(tmp_path)
    payload = _payload(root)
    text = "\ufeff" + _fence(payload).replace("\n", "\r\n")
    first = parse_proposal_response(text, root)
    second = parse_proposal_response(text, root)
    assert first is not None and second is not None
    assert [item.path for item in first.files] == ["service.py", "models.py"]
    assert first.to_change_set_entries() == second.to_change_set_entries()
    assert extract_proposal_payload(text) is not None


def test_missing_content_duplicate_paths_and_oversize_are_rejected(tmp_path: Path) -> None:
    root, _service = _workspace(tmp_path)
    missing = _payload(root)
    missing["files"][0].pop("proposed_content")
    with pytest.raises(ChangeProposalFormatError, match="missing proposed_content"):
        parse_proposal_response(_fence(missing), root)
    duplicate = _payload(root)
    duplicate["files"].append(dict(duplicate["files"][0]))
    with pytest.raises(ChangeProposalFormatError, match="Duplicate target path"):
        parse_proposal_response(_fence(duplicate), root)
    oversized = _fence(_payload(root)) + (" " * 2_000_100)
    with pytest.raises(ChangeProposalFormatError, match="maximum proposal size"):
        parse_proposal_response(oversized, root)


def test_invalid_proposal_never_creates_a_change_set(tmp_path: Path) -> None:
    root, service = _workspace(tmp_path)
    payload = _payload(root)
    payload.pop("summary")
    with pytest.raises(ChangeProposalFormatError):
        create_change_set_from_response(
            "```kali-change-proposal\n" + json.dumps(payload) + "\n```",
            service,
            root,
        )
    assert service.list_all() == []
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"
