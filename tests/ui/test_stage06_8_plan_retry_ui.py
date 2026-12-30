"""Stage 06.8 — a rejected implementation plan offers exactly one bounded retry."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.integrations.kilo_cli import KiloStatus
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.qt import QPushButton
from aura.ui.widgets.chat_panel import ChatPanel


def _panel(qapp, app_state, tmp_path: Path) -> ChatPanel:
    (tmp_path / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    app_state.change_set_service = ChangeSetService(
        ChangeProposalService(
            coordinator=AgentCoordinator(), application_root=tmp_path / "app-data-068"
        )
    )
    panel = ChatPanel(app_state)
    panel._kilo_task_id = "task-plan-retry"
    panel._kilo_task_cwd = str(tmp_path)
    panel._kilo_files_inspected = ["service.py"]
    panel._start_coding_task(
        root=tmp_path,
        title="Update service",
        request_summary="Return two",
        conversation_id="conv-068",
    )
    panel._kilo_discovery_status = KiloStatus(
        True, path="kilo", version="test", acp_supported=True
    )
    return panel


def test_rejected_plan_offers_single_retry(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    panel = _panel(qapp, app_state, tmp_path)
    malformed = '```kali-implementation-plan\n{"type": "kali_implementation_plan"}\n```'
    assert panel._handle_kilo_plan(malformed) is None
    assert panel._plan_retry_available is True
    card = panel._plan_failure_cards[-1]
    button = card.findChild(QPushButton, "retryPlanButton")
    assert button is not None
    assert "Retry" in button.text()

    calls: list[tuple[tuple, dict]] = []
    monkeypatch.setattr(
        panel, "_start_kilo_task", lambda *args, **kwargs: calls.append((args, kwargs))
    )
    assert panel._request_plan_retry() is True
    assert panel._request_plan_retry() is False
    assert len(calls) == 1
    prompt, kwargs = calls[0][0][0], calls[0][1]
    assert "kali-implementation-plan" in prompt
    assert kwargs.get("proposal_retry") is True
    assert panel._plan_retry_available is False
    panel.deleteLater()


def test_plan_without_a_file_inspection_is_rejected_and_retried(
    qapp, app_state, tmp_path: Path
) -> None:
    panel = _panel(qapp, app_state, tmp_path)
    panel._kilo_files_inspected = []
    fabricated = (
        '```kali-implementation-plan\n'
        '{"type": "kali_implementation_plan", "title": "Invented", '
        '"objective": "Guess", "files_expected_changed": ["service.py"]}\n'
        '```'
    )
    assert panel._handle_kilo_plan(fabricated) is None
    assert panel._plan_retry_available is True
    assert "no workspace file was read" in panel._plan_retry_prompt
    card = panel._plan_failure_cards[-1]
    assert card.findChild(QPushButton, "retryPlanButton") is not None
    panel.deleteLater()


def test_plan_retry_is_not_offered_when_cancelled(
    qapp, app_state, tmp_path: Path
) -> None:
    panel = _panel(qapp, app_state, tmp_path)
    panel._cancel_requested = True
    malformed = '```kali-implementation-plan\n{"type": "kali_implementation_plan"}\n```'
    assert panel._handle_kilo_plan(malformed) is None
    assert panel._plan_retry_available is False
    assert panel._request_plan_retry() is False
    panel.deleteLater()
