"""Structured envelope instructions for the read-only Kilo coding agent.

KALI parses implementation plans and change proposals only from explicit
fenced envelopes. Without these instructions a local model answers in prose
and the controlled review workflow never starts. Only mode semantics come from
Kilo's own ACP mode (``session/set_mode``); KALI no longer prefixes prose
contracts for ask/debug/review.
"""
from __future__ import annotations

from typing import Any


def plan_request_instruction() -> str:
    """Return the prompt contract for a reviewable implementation plan."""
    return (
        "You must return a structured implementation plan for this request.\n"
        "FIRST use your file listing and reading tools to find files, then read\n"
        "each file you cite. Do not write the plan until you have tool results in\n"
        "this turn; a plan without a tool call in this turn is rejected.\n"
        "Use workspace-relative paths exactly as returned by the tools.\n"
        "Return exactly one fenced code block tagged kali-implementation-plan with\n"
        "JSON fields:\n"
        "{\n"
        '  "type": "kali_implementation_plan",\n'
        '  "version": 1,\n'
        '  "title": "short plan title",\n'
        '  "objective": "what will be achieved",\n'
        '  "user_request_summary": "the user request",\n'
        '  "expected_outcome": "observable result",\n'
        '  "validation_suggestions": ["how to verify"],\n'
        '  "files_to_inspect": ["workspace-relative/path"],\n'
        '  "files_expected_changed": ["workspace-relative/path"],\n'
        '  "unverified_assumptions": [],\n'
        '  "steps": [{\n'
        '    "step_id": "step-1",\n'
        '    "order": 1,\n'
        '    "description": "concrete change",\n'
        '    "rationale": "why this is needed",\n'
        '    "dependencies": [],\n'
        '    "evidence": ["inspected with a tool in this turn"],\n'
        '    "expected_files": ["workspace-relative/path"],\n'
        '    "validation_criteria": ["test or check"]\n'
        "  }]\n"
        "}\n"
        "Rules: every evidence path must be a file you actually inspected with a tool\n"
        "in this turn; do not invent files; do not modify the workspace or request\n"
        "write access; no prose outside the fenced block."
    )


def proposal_request_instruction(plan: Any, *, task_id: str = "") -> str:
    """Return the prompt contract for a change proposal tied to an accepted plan."""
    plan_id = str(getattr(plan, "plan_id", "") or "")
    revision = int(getattr(plan, "revision", 0) or 0)
    title = str(getattr(plan, "title", "") or "")
    objective = str(getattr(plan, "objective", "") or "")
    step_ids = [
        str(getattr(step, "step_id", "") or "")
        for step in (getattr(plan, "steps", []) or [])
        if getattr(step, "step_id", "")
    ]
    changed = list(getattr(plan, "files_expected_changed", []) or [])
    task_line = f'  "task_id": "{task_id}",\n' if task_id else '  "task_id": "",\n'
    return (
        "Turn the accepted plan below into reviewable change drafts.\n"
        "FIRST use your file reading tools on every target file; do not draft a\n"
        "change until you have read the file in this turn.\n"
        "Do not write workspace files, run shell commands, or approve/apply anything.\n"
        "Return exactly one fenced code block tagged kali-change-proposal with this\n"
        "JSON schema:\n"
        f"Accepted plan: {plan_id} (revision {revision}), {title}: {objective}\n"
        f"Plan steps: {', '.join(step_ids) or '(see plan)'}\n"
        f"Expected changed files: {', '.join(changed) or '(choose from the plan)'}\n"
        "{\n"
        '  "type": "kali_change_proposal",\n'
        '  "version": 1,\n'
        '  "summary": "short summary",\n'
        '  "rationale": "why the change is needed",\n'
        + task_line
        + '  "verification_suggestions": ["how to verify"],\n'
        f'  "plan_id": "{plan_id}",\n'
        f'  "plan_revision": {revision},\n'
        '  "files": [{\n'
        '    "path": "workspace-relative/path",\n'
        '    "operation": "replace",\n'
        '    "explanation": "what changed in this file",\n'
        '    "proposed_content": "complete new file content",\n'
        f'    "plan_id": "{plan_id}",\n'
        f'    "plan_revision": {revision},\n'
        '    "step_ids": ["step-1"],\n'
        '    "evidence": ["workspace-relative/path"]\n'
        "  }]\n"
        "}\n"
        "Rules: proposed_content is the complete replacement file text; stay within\n"
        "the accepted plan scope; no prose outside the fenced block."
    )
