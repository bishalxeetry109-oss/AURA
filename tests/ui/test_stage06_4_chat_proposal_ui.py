"""Stage 06.4 chat proposal entry point and end-to-end proposal workflow UI."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.change_proposals import ChangeProposalService, ProposalPermissionDenied
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.qt import QLabel, QPushButton
from aura.ui.widgets.chat_panel import ChatPanel


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")).hexdigest()


def _workspace(tmp_path: Path, *, app_data_name: str = "app-data"):
    root = tmp_path
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (root / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(),
        application_root=tmp_path / app_data_name,
    )
    service = ChangeSetService(proposal_service)
    return service


def _payload(root: Path, *, hashes: bool = False) -> dict:
    files = [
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
    ]
    if hashes:
        files[0]["expected_original_hash"] = _sha_text(
            (root / "service.py").read_text(encoding="utf-8")
        )
    return {
        "type": "kali_change_proposal",
        "version": 1,
        "summary": "Update service and model behavior",
        "rationale": "Keep the feature coherent",
        "task_id": "task-ui-064",
        "verification_suggestions": ["Run targeted tests"],
        "files": files,
    }


def _fence(payload: dict) -> str:
    return "Here is the proposal.\n\n```kali-change-proposal\n" + json.dumps(payload) + "\n```"


def _panel(qapp, app_state, service):
    app_state.change_set_service = service
    panel = ChatPanel(app_state)
    panel._kilo_task_cwd = str(app_state.workspace.root)
    panel._kilo_task_id = "task-kilo-064"
    return panel


def _card_text(panel, change_set_id: str) -> str:
    card = panel._change_set_cards[change_set_id]
    return "\n".join(
        label.text() for label in card.findChildren(QLabel) if label.text()
    )


def test_chat_creates_review_card_and_review_entry_point(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}
    change_set = panel._handle_kilo_change_proposal(_fence(_payload(tmp_path)), "sess-1")
    assert change_set is not None
    assert service.get(change_set.change_set_id) is change_set
    assert change_set.state is ChangeSetState.READY_FOR_REVIEW
    assert change_set.summary == "Update service and model behavior"
    text = _card_text(panel, change_set.change_set_id)
    assert "2 file(s)" in text
    assert "service.py" in text and "models.py" in text
    assert "Update service and model behavior" in text
    assert "Validation: valid" in text
    assert "State: ready_for_review" in text
    assert {name: _sha(tmp_path / name) for name in original} == original

    requested = []
    panel.change_set_review_requested.connect(requested.append)
    button = panel._change_set_cards[change_set.change_set_id].findChild(
        QPushButton, "openChangeSetReviewButton"
    )
    assert button is not None
    button.click()
    qapp.processEvents()
    assert requested and requested[0] is change_set
    panel.deleteLater()


def test_chat_reject_action_never_writes_and_updates_card_status(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}
    change_set = panel._handle_kilo_change_proposal(_fence(_payload(tmp_path)))
    assert change_set is not None
    panel._reject_change_set_from_chat(change_set)
    assert service.get(change_set.change_set_id).state is ChangeSetState.REJECTED
    assert {name: _sha(tmp_path / name) for name in original} == original
    text = _card_text(panel, change_set.change_set_id)
    assert "State: rejected" in text
    panel.deleteLater()


def test_chat_invalid_payload_reports_validation_failure_without_change_set(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}
    payload = _payload(tmp_path)
    payload.pop("summary")
    result = panel._handle_kilo_change_proposal(
        "```kali-change-proposal\n" + json.dumps(payload) + "\n```"
    )
    assert result is None
    assert service.list_all() == []
    assert getattr(panel, "_last_change_set_error", "")
    assert "Validation failed" in panel.transcript.toPlainText()
    assert {name: _sha(tmp_path / name) for name in original} == original
    panel.deleteLater()


def test_chat_workspace_switch_and_stale_hash_do_not_create_proposal(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}
    other = tmp_path / "other-workspace"
    other.mkdir()
    panel._kilo_task_cwd = str(other)
    result = panel._handle_kilo_change_proposal(_fence(_payload(tmp_path)))
    assert result is None
    assert service.list_all() == []
    assert "Workspace changed during generation" in panel.transcript.toPlainText()
    assert {name: _sha(tmp_path / name) for name in original} == original

    panel._kilo_task_cwd = str(tmp_path)
    payload = _payload(tmp_path, hashes=True)
    (tmp_path / "service.py").write_text("def run():\n    return 99\n", encoding="utf-8")
    changed = _sha(tmp_path / "service.py")
    result = panel._handle_kilo_change_proposal(_fence(payload))
    assert result is None
    assert service.list_all() == []
    assert _sha(tmp_path / "service.py") == changed
    assert "Stale proposal" in panel.transcript.toPlainText()
    panel.deleteLater()


def test_chat_acp_cancellation_creates_no_proposal(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}

    class _DummyAssistant:
        kind = "assistant"
        raw_text = _fence(_payload(tmp_path))

        def set_text(self, *_args, **_kwargs):
            return None

    panel._active_assistant = _DummyAssistant()
    panel._cancel_requested = True
    for name in (
        "_render_kilo_prompt_without_agent",
        "_finalize_kilo_changes",
        "_create_turn_checkpoint",
        "_set_saved_kilo_session_status",
        "_maybe_title_session",
        "_sync_kilo_session_actions",
    ):
        monkeypatch.setattr(panel, name, lambda *args, **kwargs: None)
    panel._on_kilo_done(0, "sess-cancel", "cancelled")
    assert service.list_all() == []
    assert getattr(panel, "_last_change_set_id", "") == ""
    assert {name: _sha(tmp_path / name) for name in original} == original
    panel.deleteLater()


def test_end_to_end_chat_proposal_apply_verify_rollback_and_hashes(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}
    change_set = panel._handle_kilo_change_proposal(
        _fence(_payload(tmp_path, hashes=True)), "sess-e2e"
    )
    assert change_set is not None
    for item in change_set.files:
        service.review_file(
            change_set.change_set_id, item.proposal_id, workspace_root=tmp_path
        )
    with pytest.raises(ProposalPermissionDenied):
        service.approve(change_set.change_set_id, actor="model", workspace_root=tmp_path)
    service.approve(change_set.change_set_id, workspace_root=tmp_path)
    assert {name: _sha(tmp_path / name) for name in original} == original
    denied = service.apply_change_set(
        change_set.change_set_id, workspace_root=tmp_path, actor="model"
    )
    assert denied.allowed is False
    assert {name: _sha(tmp_path / name) for name in original} == original
    applied = service.apply_change_set(change_set.change_set_id, workspace_root=tmp_path)
    assert applied.allowed is True
    assert (tmp_path / "service.py").read_text(encoding="utf-8") == "def run():\n    return 2\n"
    assert (tmp_path / "models.py").read_text(encoding="utf-8") == "VALUE = 2\n"
    verified = service.verify_change_set(change_set.change_set_id, workspace_root=tmp_path)
    assert verified.allowed is True
    assert change_set.state is ChangeSetState.VERIFIED
    model_rollback = service.rollback_change_set(
        change_set.change_set_id, workspace_root=tmp_path, actor="model"
    )
    assert model_rollback.allowed is False
    rolled = service.rollback_change_set(change_set.change_set_id, workspace_root=tmp_path)
    assert rolled.allowed is True
    assert change_set.state is ChangeSetState.ROLLED_BACK
    assert {name: _sha(tmp_path / name) for name in original} == original
    panel.refresh_change_set_status(change_set.change_set_id)
    status = panel._change_set_status_labels[change_set.change_set_id].text()
    assert "State: rolled_back" in status
    panel.deleteLater()


def _stub_kilo_completion_side_effects(panel, monkeypatch) -> None:
    for name in (
        "_render_kilo_prompt_without_agent",
        "_finalize_kilo_changes",
        "_create_turn_checkpoint",
        "_set_saved_kilo_session_status",
        "_maybe_title_session",
        "_sync_kilo_session_actions",
    ):
        monkeypatch.setattr(panel, name, lambda *args, **kwargs: None)


def test_on_kilo_done_creates_reviewable_change_set_without_applying(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}

    class _Assistant:
        kind = "assistant"
        raw_text = _fence(_payload(tmp_path, hashes=True))

        def set_text(self, *_args, **_kwargs):
            return None

    panel._active_assistant = _Assistant()
    _stub_kilo_completion_side_effects(panel, monkeypatch)
    panel._on_kilo_done(0, "sess-complete", "end_turn")

    assert panel._last_change_set_id
    change_set = service.get(panel._last_change_set_id)
    assert change_set is not None
    assert change_set.state is ChangeSetState.READY_FOR_REVIEW
    assert panel._last_change_set_id in panel._change_set_cards
    assert {name: _sha(tmp_path / name) for name in original} == original
    panel.deleteLater()


def test_on_kilo_done_ignores_raw_tool_json_and_does_not_create_change_set(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}

    class _Assistant:
        kind = "assistant"
        raw_text = json.dumps(
            {"name": "write_file", "arguments": {"path": "service.py", "content": "changed"}}
        )

        def set_text(self, *_args, **_kwargs):
            return None

    panel._active_assistant = _Assistant()
    _stub_kilo_completion_side_effects(panel, monkeypatch)
    panel._on_kilo_done(0, "sess-tool-json", "end_turn")

    assert service.list_all() == []
    assert getattr(panel, "_last_change_set_id", "") == ""
    assert {name: _sha(tmp_path / name) for name in original} == original
    assert "[agent response]" in panel.transcript.toPlainText()
    panel.deleteLater()


def test_on_kilo_failed_timeout_never_creates_change_set(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}

    class _Assistant:
        kind = "assistant"
        raw_text = _fence(_payload(tmp_path))

        def set_text(self, *_args, **_kwargs):
            return None

    panel._active_assistant = _Assistant()
    _stub_kilo_completion_side_effects(panel, monkeypatch)
    panel._on_kilo_failed("Kilo ACP prompt timed out (prompt)")

    assert service.list_all() == []
    assert panel._kilo_timeout_stage == "prompt"
    assert "[error]" in panel.transcript.toPlainText()
    assert {name: _sha(tmp_path / name) for name in original} == original
    panel.deleteLater()


def test_chat_reports_closed_service_and_duplicate_proposal_errors(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    original = {name: _sha(tmp_path / name) for name in ("service.py", "models.py")}

    first = panel._handle_kilo_change_proposal(_fence(_payload(tmp_path)))
    assert first is not None
    duplicate = panel._handle_kilo_change_proposal(_fence(_payload(tmp_path)))
    assert duplicate is None
    assert [item.change_set_id for item in service.list_all()] == [first.change_set_id]
    assert "Proposal could not be created" in panel.transcript.toPlainText()
    assert {name: _sha(tmp_path / name) for name in original} == original

    service.close()
    panel._last_change_set_error = ""
    result = panel._handle_kilo_change_proposal(_fence(_payload(tmp_path)))
    assert result is None
    assert "closed" in panel._last_change_set_error.lower()
    assert {name: _sha(tmp_path / name) for name in original} == original
    panel.deleteLater()


def test_chat_card_shows_stale_warning_when_target_changes(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _workspace(tmp_path)
    panel = _panel(qapp, app_state, service)
    change_set = panel._handle_kilo_change_proposal(_fence(_payload(tmp_path)))
    assert change_set is not None
    (tmp_path / "service.py").write_text("def run():\n    return 7\n", encoding="utf-8")
    changed = _sha(tmp_path / "service.py")

    panel.refresh_change_set_status(change_set.change_set_id)
    status = panel._change_set_status_labels[change_set.change_set_id].text()
    assert "Warning:" in status
    assert change_set.state is ChangeSetState.INVALIDATED
    assert _sha(tmp_path / "service.py") == changed
    panel.deleteLater()
