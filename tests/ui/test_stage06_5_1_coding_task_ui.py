"""Stage 06.5.1 ChatPanel coding-task progress and duplicate-completion guard."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.coding_tasks import CodingTaskState
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.widgets.chat_panel import ChatPanel


def _ws(tmp_path: Path) -> ChangeSetService:
    (tmp_path / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    return ChangeSetService(proposal_service)


def _response() -> str:
    payload = {
        "type": "kali_change_proposal",
        "version": 1,
        "summary": "Task UI change",
        "rationale": "Keep task progress linked",
        "task_id": "ui-task-065",
        "files": [
            {
                "path": "service.py",
                "explanation": "Return two",
                "operation": "replace",
                "proposed_content": "def run():\n    return 2\n",
            }
        ],
    }
    return "```kali-change-proposal\n" + json.dumps(payload) + "\n```"


def test_chat_task_progress_links_change_set_and_ignores_duplicate_completion(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _ws(tmp_path)
    app_state.change_set_service = service
    panel = ChatPanel(app_state)
    panel._kilo_task_id = "task-ui-065"
    panel._kilo_task_cwd = str(tmp_path)
    panel._start_coding_task(
        root=tmp_path,
        title="Update service",
        request_summary="Return two",
        conversation_id="conv-ui",
    )
    task = panel._coding_task_service().get("task-ui-065")
    assert task is not None
    assert task.state is CodingTaskState.INSPECTING
    panel.task_card.setVisible(True)
    panel._update_coding_task_label(task.state.value)
    assert "Inspecting workspace" in panel.coding_task_label.text()

    first = panel._handle_kilo_change_proposal(_response(), "sess-ui")
    assert first is not None
    assert task.change_set_id == first.change_set_id
    assert task.state is CodingTaskState.WAITING_FOR_REVIEW
    assert panel.coding_task_label.text() == "Waiting for your review"
    second = panel._handle_kilo_change_proposal(_response(), "sess-ui")
    assert second is None
    assert len(service.list_all()) == 1
    panel.deleteLater()
