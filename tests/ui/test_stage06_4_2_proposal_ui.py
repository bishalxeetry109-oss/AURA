"""Stage 06.4.2 proposal provenance, failure-state and bounded-retry UI tests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.kilo_change_proposals import (
    ProposalResponseProvenance,
    response_digest,
)
from aura.integrations.kilo_acp import (
    AgentMessageDelta,
    AgentThoughtDelta,
    ToolCallStart,
)
from aura.integrations.kilo_cli import KiloStatus
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.qt import QLabel, QPushButton
from aura.ui.widgets.chat_panel import ChatPanel


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _workspace(tmp_path: Path):
    (tmp_path / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (tmp_path / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    service = ChangeSetService(
        ChangeProposalService(
            coordinator=AgentCoordinator(),
            application_root=tmp_path / "app-data-0642",
        )
    )
    return service


def _payload(tmp_path: Path) -> dict:
    return {
        "type": "kali_change_proposal",
        "version": 1,
        "summary": "Update both files",
        "rationale": "Keep them aligned",
        "task_id": "model-task",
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
    return "```kali-change-proposal\n" + json.dumps(payload) + "\n```"


def _panel(qapp, app_state, tmp_path: Path):
    service = _workspace(tmp_path)
    app_state.change_set_service = service
    panel = ChatPanel(app_state)
    panel._kilo_task_cwd = str(tmp_path)
    panel._kilo_task_id = "task-ui-0642"
    panel._kilo_session_id = "sess-ui"
    return panel, service


def _stub_done_side_effects(panel, monkeypatch) -> None:
    for name in (
        "_render_kilo_prompt_without_agent",
        "_finalize_kilo_changes",
        "_create_turn_checkpoint",
        "_set_saved_kilo_session_status",
        "_maybe_title_session",
        "_sync_kilo_session_actions",
    ):
        monkeypatch.setattr(panel, name, lambda *args, **kwargs: None)


class _Assistant:
    kind = "assistant"

    def __init__(self, text: str) -> None:
        self.raw_text = text

    def set_text(self, *_args, **_kwargs):
        return None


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
        {"session_id": "sess-other"},
        {"task_id": "task-other"},
    ],
)
def test_provenance_rejects_non_completed_wrong_source_and_wrong_identity(
    qapp, app_state, tmp_path: Path, overrides: dict
) -> None:
    panel, service = _panel(qapp, app_state, tmp_path)
    text = _fence(_payload(tmp_path))
    values = {
        "session_id": "sess-ui",
        "task_id": "task-ui-0642",
        "workspace_root": str(tmp_path),
        "conversation_id": "conv-ui",
        "response_sha256": response_digest(text),
    }
    values.update(overrides)
    provenance = ProposalResponseProvenance(**values)
    result = panel._handle_kilo_change_proposal(
        text, "sess-ui", provenance=provenance
    )
    assert result is None
    assert service.list_all() == []
    assert panel._proposal_lifecycle_state == "response_rejected"
    assert [name for name in ("service.py", "models.py") if (tmp_path / name).exists()]
    panel.deleteLater()


def test_wrong_workspace_provenance_and_streaming_events_create_no_proposal(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    panel, service = _panel(qapp, app_state, tmp_path)
    text = _fence(_payload(tmp_path))
    other = tmp_path / "other"

    provenance = ProposalResponseProvenance(
        session_id="sess-ui",
        task_id="task-ui-0642",
        workspace_root=str(other),
        response_sha256=response_digest(text),
    )
    assert (
        panel._handle_kilo_change_proposal(text, "sess-ui", provenance=provenance)
        is None
    )
    assert service.list_all() == []

    calls: list[tuple] = []
    monkeypatch.setattr(
        panel,
        "_handle_kilo_change_proposal",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    panel._on_kilo_event(AgentMessageDelta("sess-ui", text))
    panel._flush_stream_buffer(final=False)
    panel._on_kilo_event(AgentThoughtDelta("sess-ui", text))
    panel._on_kilo_event(ToolCallStart("sess-ui", "call-1", "read", "{}", {}))
    panel._flush_stream_buffer(final=True)
    assert calls == []
    assert service.list_all() == []
    panel.deleteLater()


def test_on_kilo_done_wrong_session_is_rejected_but_valid_session_creates_one(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    panel, service = _panel(qapp, app_state, tmp_path)
    panel._active_assistant = _Assistant(_fence(_payload(tmp_path)))
    _stub_done_side_effects(panel, monkeypatch)
    panel._on_kilo_done(0, "sess-other", "end_turn")
    assert service.list_all() == []
    assert "different ACP session" in panel.transcript.toPlainText()

    panel._active_assistant = _Assistant(_fence(_payload(tmp_path)))
    panel._on_kilo_done(0, "sess-ui", "end_turn")
    assert len(service.list_all()) == 1
    panel.deleteLater()


def test_format_failure_offers_bounded_retry_and_never_duplicates(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    panel, service = _panel(qapp, app_state, tmp_path)
    panel._kilo_discovery_status = KiloStatus(
        True, path="kilo", version="test", acp_supported=True
    )
    panel._last_prompt = "Update the files"
    payload = _payload(tmp_path)
    payload.pop("summary")
    assert (
        panel._handle_kilo_change_proposal(
            "```kali-change-proposal\n" + json.dumps(payload) + "\n```",
            "sess-ui",
        )
        is None
    )
    assert service.list_all() == []
    assert panel._proposal_lifecycle_state == "format_rejected"
    assert panel._proposal_retry_available is True
    card = panel._proposal_failure_cards[-1]
    text = "\n".join(label.text() for label in card.findChildren(QLabel))
    assert "Format rejected" in text
    retry_btn = card.findChild(QPushButton, "retryChangeSetProposalButton")
    assert retry_btn is not None and retry_btn.text() == "Retry once"

    calls: list[dict] = []
    monkeypatch.setattr(
        panel,
        "_start_kilo_task",
        lambda *args, **kwargs: calls.append(kwargs),
    )
    assert panel._request_proposal_retry() is True
    assert panel._request_proposal_retry() is False
    assert len(calls) == 1
    assert calls[0]["proposal_retry"] is True
    assert service.list_all() == []

    valid = panel._handle_kilo_change_proposal(
        _fence(_payload(tmp_path)), "sess-ui"
    )
    assert valid is not None
    assert len(service.list_all()) == 1
    assert panel._proposal_retry_available is False
    assert panel._request_proposal_retry() is False
    assert len(service.list_all()) == 1
    panel.deleteLater()


def test_cancellation_and_timeout_never_offer_retry_or_create_proposal(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    panel, service = _panel(qapp, app_state, tmp_path)
    _stub_done_side_effects(panel, monkeypatch)
    panel._active_assistant = _Assistant(_fence(_payload(tmp_path)))
    panel._cancel_requested = True
    panel._on_kilo_done(0, "sess-ui", "cancelled")
    assert service.list_all() == []
    assert panel._proposal_lifecycle_state == "cancelled"
    assert panel._proposal_retry_available is False

    panel._cancel_requested = False
    panel._active_assistant = _Assistant(_fence(_payload(tmp_path)))
    panel._on_kilo_failed("Kilo ACP prompt timed out (prompt)")
    assert service.list_all() == []
    assert panel._proposal_lifecycle_state == "timeout"
    assert panel._proposal_retry_available is False
    panel.deleteLater()
