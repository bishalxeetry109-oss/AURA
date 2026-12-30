"""Stage 06.5.3 ChatPanel scope explanations, drift actions and rejection UI."""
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
from aura.ui.qt import QLabel, QPushButton
from aura.ui.widgets.chat_panel import ChatPanel


def _ws(tmp_path: Path) -> ChangeSetService:
    (tmp_path / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (tmp_path / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    return ChangeSetService(proposal_service)


def _plan_payload(
    *, task_id: str = "task-scope-ui", two_steps: bool = False
) -> str:
    payload = {
        "type": "kali_implementation_plan",
        "version": 1,
        "task_id": task_id,
        "title": "Update service behavior",
        "objective": "Return two from service.py",
        "user_request_summary": "Return two",
        "expected_outcome": "Service returns two",
        "validation_suggestions": ["Run tests"],
        "files_to_inspect": ["service.py", "models.py"],
        "files_expected_changed": ["service.py", "models.py"]
        if two_steps
        else ["service.py"],
        "unverified_assumptions": [],
        "steps": [
            {
                "step_id": "step-1",
                "order": 1,
                "description": "Inspect and update service.py",
                "rationale": "Confirm current behavior",
                "dependencies": [],
                "evidence": ["service.py"],
                "expected_files": ["service.py"],
                "validation_criteria": ["Behavior understood"],
            }
        ]
        + (
            [
                {
                    "step_id": "step-2",
                    "order": 2,
                    "description": "Update models.py",
                    "rationale": "Keep model aligned",
                    "dependencies": ["step-1"],
                    "evidence": ["models.py"],
                    "expected_files": ["models.py"],
                    "validation_criteria": ["Models valid"],
                }
            ]
            if two_steps
            else []
        ),
    }
    return "```kali-implementation-plan\n" + json.dumps(payload) + "\n```"


def _proposal_payload(
    plan=None,
    *,
    task_id: str = "task-scope-ui",
    path: str = "service.py",
    content: str = "def run():\n    return 2\n",
    step_id: str = "step-1",
) -> str:
    item = {
        "path": path,
        "explanation": "Change " + path,
        "operation": "replace",
        "proposed_content": content,
    }
    if plan is not None:
        item.update(
            {
                "plan_id": plan.plan_id,
                "plan_revision": plan.revision,
                "step_ids": [step_id],
                "evidence": [path],
            }
        )
    return "```kali-change-proposal\n" + json.dumps(
        {
            "type": "kali_change_proposal",
            "version": 1,
            "summary": "Update service",
            "rationale": "Implement the plan",
            "task_id": task_id,
            "files": [item],
        }
    ) + "\n```"


def _panel(qapp, app_state, service, tmp_path: Path) -> ChatPanel:
    app_state.change_set_service = service
    panel = ChatPanel(app_state)
    panel._kilo_task_id = "task-scope-ui"
    panel._kilo_task_cwd = str(tmp_path)
    panel._start_coding_task(
        root=tmp_path,
        title="Update service",
        request_summary="Return two",
        conversation_id="conv-ui",
    )
    panel._kilo_files_inspected = ["service.py"]
    return panel


def test_scope_ui_explains_plan_proposal_and_actions(qapp, app_state, tmp_path: Path) -> None:
    service = _ws(tmp_path)
    panel = _panel(qapp, app_state, service, tmp_path)
    plan = panel._handle_kilo_plan(_plan_payload())
    assert plan is not None
    assert panel._accept_plan_from_chat(plan) is True
    plan_card = panel._plan_cards[plan.plan_id]
    assert plan_card.findChild(QPushButton, "viewImplementationPlanScopeButton") is not None
    change_set = panel._handle_kilo_change_proposal(_proposal_payload(plan))
    assert change_set is not None
    card = panel._change_set_cards[change_set.change_set_id]
    scope_label = card.findChild(QLabel, "changeSetScopeLabel")
    assert scope_label is not None
    text = scope_label.text()
    assert "Accepted plan revision: 1" in text
    assert "Scope validation: valid" in text
    assert "service.py" in text
    assert "Step(s): step-1" in text
    assert card.findChild(QPushButton, "viewChangeSetScopeButton") is not None
    assert card.findChild(QPushButton, "viewScopeDiscrepancyButton") is not None
    assert card.findChild(QPushButton, "requestScopePlanRevisionButton") is not None
    assert card.findChild(QPushButton, "openChangeSetReviewButton") is not None
    step = plan.steps[0]
    assert step.status.value == "waiting_for_review"
    panel.deleteLater()


def test_missing_plan_provenance_is_rejected_before_changeset(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _ws(tmp_path)
    panel = _panel(qapp, app_state, service, tmp_path)
    plan = panel._handle_kilo_plan(_plan_payload())
    assert plan is not None
    assert panel._accept_plan_from_chat(plan) is True
    result = panel._handle_kilo_change_proposal(_proposal_payload(None))
    assert result is None
    assert service.list_all() == []
    assert plan.scope_errors
    panel.deleteLater()


def test_scope_rejection_and_user_driven_revision_workflow(
    qapp, app_state, tmp_path: Path
) -> None:
    service = _ws(tmp_path)
    panel = _panel(qapp, app_state, service, tmp_path)
    plan = panel._handle_kilo_plan(_plan_payload())
    assert plan is not None
    assert panel._accept_plan_from_chat(plan) is True
    # Proposal without plan association is blocked and no change set is created.
    assert panel._handle_kilo_change_proposal(_proposal_payload(None)) is None
    assert service.list_all() == []
    # User explicitly requests a plan revision; old plan acceptance is withdrawn.
    assert panel._request_plan_revision_by_id(plan.plan_id) is True
    assert plan.user_decision.value == "revision_requested"
    task = panel._coding_task_service().get("task-scope-ui")
    assert task is not None
    assert task.state is CodingTaskState.PLAN_REVISION_REQUESTED
    # Old proposal cannot be applied under the requested revision.
    assert panel._handle_kilo_change_proposal(_proposal_payload(plan)) is None
    assert service.list_all() == []
    panel.deleteLater()


def test_multi_step_proposals_are_tracked_independently(qapp, app_state, tmp_path: Path) -> None:
    service = _ws(tmp_path)
    panel = _panel(qapp, app_state, service, tmp_path)
    panel._kilo_files_inspected = ["service.py", "models.py"]
    plan = panel._handle_kilo_plan(_plan_payload(two_steps=True))
    assert plan is not None
    assert panel._accept_plan_from_chat(plan) is True
    first = panel._handle_kilo_change_proposal(_proposal_payload(plan))
    assert first is not None
    # The same plan step cannot receive a duplicate proposal.
    duplicate = panel._handle_kilo_change_proposal(_proposal_payload(plan))
    assert duplicate is None
    second = panel._handle_kilo_change_proposal(
        _proposal_payload(
            plan,
            path="models.py",
            content="VALUE = 2\n",
            step_id="step-2",
        )
    )
    assert second is not None
    task = panel._coding_task_service().get("task-scope-ui")
    assert task is not None
    assert task.change_set_ids == [first.change_set_id, second.change_set_id]
    by_id = {step.step_id: step for step in plan.steps}
    assert by_id["step-1"].status.value == "waiting_for_review"
    assert by_id["step-2"].status.value == "waiting_for_review"
    assert len(service.list_all()) == 2
    panel.deleteLater()
