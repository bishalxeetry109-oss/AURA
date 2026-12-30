"""Stage 03: project rule consolidation and prompt-overhead guards."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from aura.core import agent_instructions
from aura.core.context_budget import estimate_tokens
from aura.core.prompt_layout import assemble_prompt, clip_block

ROOT = Path(__file__).resolve().parents[2]


def test_project_rule_files_stay_compact_and_keep_security() -> None:
    files = (
        ROOT / "AGENTS.md",
        ROOT / ".kilocode" / "rules" / "workflow.md",
        ROOT / ".kilocode" / "rules" / "autonomous-loop.md",
    )
    texts = {path: path.read_text(encoding="utf-8") for path in files}
    total_bytes = sum(len(text) for text in texts.values())
    assert total_bytes < 2000
    agents = texts[files[0]]
    assert "Kilo ACP is the only agent runtime" in agents
    assert "Never request or use direct" in agents
    workflow = texts[files[1]]
    loop = texts[files[2]]
    assert "Orient once" in workflow
    assert "Orient:" not in loop
    assert "Baseline:" not in loop


def test_plan_and_proposal_prompts_stay_bounded() -> None:
    plan = SimpleNamespace(
        plan_id="plan-1",
        revision=1,
        title="t",
        objective="o",
        steps=[SimpleNamespace(step_id="s1")],
        files_expected_changed=["a.py"],
    )
    plan_text = agent_instructions.plan_request_instruction()
    proposal_text = agent_instructions.proposal_request_instruction(plan)
    assert estimate_tokens(plan_text) < 380
    assert estimate_tokens(proposal_text) < 430
    assert "inspected with a tool" in plan_text
    assert "files_to_inspect" in plan_text
    assert "kali-change-proposal" in proposal_text
    assert "proposed_content" in proposal_text


def test_clip_block_bounds_large_context_without_touching_small() -> None:
    assert clip_block("  short block  ", 100) == "short block"
    clipped = clip_block("x" * 5000, 1000)
    assert len(clipped) <= 1000
    assert clipped.endswith("… [truncated]")
    assert clip_block("abc", 0) == "abc"


def test_assemble_prompt_keeps_static_order_and_user_text_last() -> None:
    prompt = assemble_prompt(
        [("repo-map", "map"), ("editor-context", "file")],
        [],
        user_text="explain",
    )
    assert prompt.startswith("[editor-context]")
    assert prompt.index("[editor-context]") < prompt.index("[repo-map]")
    assert prompt.rstrip().endswith("explain")
