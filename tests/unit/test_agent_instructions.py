"""Prompt contracts for structured KALI plan and proposal envelopes."""
from __future__ import annotations

from types import SimpleNamespace

from aura.core.agent_instructions import (
    plan_request_instruction,
    proposal_request_instruction,
)


def test_plan_request_names_the_envelope_and_required_evidence() -> None:
    text = plan_request_instruction()
    assert "kali-implementation-plan" in text
    assert '"type": "kali_implementation_plan"' in text
    assert "files_to_inspect" in text
    assert "steps" in text
    assert "inspected with a tool" in text


def test_proposal_request_is_bound_to_the_accepted_plan() -> None:
    plan = SimpleNamespace(
        plan_id="plan_abc123",
        revision=2,
        title="Fix average",
        objective="Return the correct mean",
        files_expected_changed=["stats.py"],
        steps=[
            SimpleNamespace(step_id="step-1"),
            SimpleNamespace(step_id="step-2"),
        ],
    )
    text = proposal_request_instruction(plan, task_id="task-9")
    assert "kali-change-proposal" in text
    assert '"type": "kali_change_proposal"' in text
    assert '"plan_id": "plan_abc123"' in text
    assert '"plan_revision": 2' in text
    assert '"task_id": "task-9"' in text
    assert "stats.py" in text
    assert "step-1, step-2" in text
    assert "proposed_content" in text
    assert "kali-change-proposal" in text
