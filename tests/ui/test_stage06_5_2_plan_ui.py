"""Stage 06.5.2 ChatPanel implementation-plan review and proposal scope."""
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
from aura.core.coding_plans import PlanPermissionDenied
from aura.core.coding_tasks import CodingTaskState
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.qt import QPushButton
from aura.ui.widgets.chat_panel import ChatPanel


def _ws(tmp_path: Path) -> ChangeSetService:
    (tmp_path / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (tmp_path / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    return ChangeSetService(proposal_service)


def _plan_payload(*, changed: list[str] | None = None, task_id: str = "task-plan-ui") -> str:
    payload = {
        "type": "kali_implementation_plan",
        "version": 1,
        "task_id": task_id,
        "title": "Update service behavior",
        "objective": "Return two from service.py",
        "user_request_summary": "Return two",
        "expected_outcome": "Service returns two",
        "validation_suggestions": ["Run tests"],
        "files_to_inspect": ["service.py"],
        "files_expected_changed": changed or ["service.py"],
        "unverified_assumptions": [],
        "steps": [
            {
                "step_id": "step-1",
                "order": 1,
                "description": "Inspect service.py",
                "rationale": "Confirm current behavior",
                "dependencies": [],
                "evidence": ["service.py"],
                "expected_files": ["service.py"],
                "validation_criteria": ["Behavior understood"],
            }
        ],
    }
    return "```kali-implementation-plan\n" + json.dumps(payload) + "\n```"


def _proposal_payload(plan=None, *, include_models: bool = False) -> str:
    plan_fields = {}
    if plan is not None:
        plan_fields = {
            "plan_id": plan.plan_id,
            "plan_revision": plan.revision,
            "step_ids": ["step-1"],
            "evidence": ["service.py"],
        }
    files = [
        {
            "path": "service.py",
            "explanation": "Return two",
            "operation": "replace",
            "proposed_content": "def run():\n    return 2\n",
            **plan_fields,
        }
    ]
    if include_models:
        files.append(
            {
                "path": "models.py",
                "explanation": "Out of scope",
                "operation": "replace",
                "proposed_content": "VALUE = 2\n",
                **plan_fields,
            }
        )
    return "```kali-change-proposal\n" + json.dumps(
        {
            "type": "kali_change_proposal",
            "version": 1,
            "summary": "Update service",
            "rationale": "Implement the plan",
            "task_id": "task-plan-ui",
            "files": files,
        }
    ) + "\n```"


def _panel(qapp, app_state, service, tmp_path: Path) -> ChatPanel:
    app_state.change_set_service = service
    panel = ChatPanel(app_state)
    panel._kilo_task_id = "task-plan-ui"
    panel._kilo_task_cwd = str(tmp_path)
    panel._start_coding_task(
        root=tmp_path,
        title="Update service",
        request_summary="Return two",
        conversation_id="conv-ui",
    )
    panel._kilo_files_inspected = ["service.py"]
    return panel


def test_plan_card_user_accept_and_accepted_plan_to_proposal(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _ws(tmp_path)
    panel = _panel(qapp, app_state, service, tmp_path)
    plan = panel._handle_kilo_plan(_plan_payload())
    assert plan is not None
    task = panel._coding_task_service().get("task-plan-ui")
    assert task is not None
    assert task.state is CodingTaskState.WAITING_FOR_PLAN_REVIEW
    card = panel._plan_cards[plan.plan_id]
    assert card.findChild(QPushButton, "acceptImplementationPlanButton") is not None
    assert card.findChild(QPushButton, "rejectImplementationPlanButton") is not None
    assert card.findChild(QPushButton, "reviseImplementationPlanButton") is not None
    assert "Waiting for your plan review" in panel.coding_task_label.text()
    assert panel._handle_kilo_plan(_plan_payload()) is None
    assert len(panel._plan_cards) == 1
    # The model cannot accept its own plan.
    with pytest.raises(PlanPermissionDenied):
        panel._coding_plan_service().accept_plan(plan.plan_id, actor="model")
    assert panel._accept_plan_from_chat(plan) is True
    assert task.state is CodingTaskState.PLAN_ACCEPTED
    assert plan.user_decision.value == "accepted"
    change_set = panel._handle_kilo_change_proposal(_proposal_payload(plan))
    assert change_set is not None
    assert [item.file_path for item in change_set.files] == ["service.py"]
    assert task.change_set_id == change_set.change_set_id
    panel.deleteLater()


def test_generate_proposal_button_routes_an_accepted_plan_prompt(
    qapp, app_state, tmp_path: Path, monkeypatch
) -> None:
    from types import SimpleNamespace

    service = _ws(tmp_path)
    panel = _panel(qapp, app_state, service, tmp_path)
    plan = panel._handle_kilo_plan(_plan_payload())
    assert plan is not None
    card = panel._plan_cards[plan.plan_id]
    button = card.findChild(QPushButton, "generateImplementationPlanProposalButton")
    assert button is not None
    calls: list[tuple[str, dict]] = []

    def fake_start(self, text, status, **kwargs):
        calls.append((text, kwargs))

    monkeypatch.setattr(panel, "_start_kilo_task", fake_start.__get__(panel))
    assert panel._generate_proposal_for_plan(plan) is False
    assert panel._accept_plan_from_chat(plan) is True
    panel._kilo_discovery_status = SimpleNamespace(available=True)
    assert panel._generate_proposal_for_plan(plan) is True
    assert len(calls) == 1
    prompt, kwargs = calls[0]
    assert "kali-change-proposal" in prompt
    assert plan.plan_id in prompt
    assert f'"plan_revision": {plan.revision}' in prompt
    assert kwargs.get("proposal_retry") is True
    panel.deleteLater()


def test_rejected_plan_cannot_generate_proposal_and_out_of_scope_is_blocked(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _ws(tmp_path)
    panel = _panel(qapp, app_state, service, tmp_path)
    plan = panel._handle_kilo_plan(_plan_payload())
    assert plan is not None
    assert panel._reject_plan_from_chat(plan) is True
    task = panel._coding_task_service().get("task-plan-ui")
    assert task.state is CodingTaskState.PLAN_REJECTED
    assert panel._handle_kilo_change_proposal(_proposal_payload(plan)) is None
    assert service.list_all() == []

    # A second task accepts a narrow plan but an out-of-scope proposal is blocked.
    panel._kilo_task_id = "task-plan-ui-2"
    panel._start_coding_task(
        root=tmp_path,
        title="Update service only",
        request_summary="Return two",
        conversation_id="conv-ui-2",
    )
    panel._kilo_files_inspected = ["service.py"]
    plan2 = panel._handle_kilo_plan(_plan_payload(task_id="task-plan-ui-2"))
    assert plan2 is not None
    assert panel._accept_plan_from_chat(plan2) is True
    assert panel._handle_kilo_change_proposal(_proposal_payload(plan2, include_models=True)) is None
    assert service.list_all() == []
    panel.deleteLater()
