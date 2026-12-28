"""Structured envelope instructions for the read-only Kilo coding agent.

KALI parses implementation plans and change proposals only from explicit
fenced envelopes. Without these instructions a local model answers in prose
and the controlled review workflow never starts.
"""
from __future__ import annotations

from typing import Any


def plan_request_instruction() -> str:
    """Return the prompt contract for a reviewable implementation plan."""
    return (
        "You must return a structured implementation plan for this request.\n"
        "FIRST call the read-only tools: `kali-ide-context_ide_list_files` to find\n"
        "files, then `kali-ide-context_ide_read_file` for each file you cite. Do not\n"
        "write the plan until you have tool results in this turn.\n"
        "Hard requirement: a plan written without a tool call in this turn is rejected.\n"
        "Never guess a file name: use paths exactly as returned by the tools, relative to\n"
        "the workspace root (for example `src/app.py`, never `C:\\...`).\n"
        "Return exactly one fenced code block tagged kali-implementation-plan containing\n"
        "JSON with these fields:\n"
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
        '    "evidence": ["workspace-relative/path"],\n'
        '    "expected_files": ["workspace-relative/path"],\n'
        '    "validation_criteria": ["test or check"]\n'
        "  }]\n"
        "}\n"
        "Rules: use only workspace-relative file paths; every evidence path must be "
        "a file you actually inspected with a tool in this turn; do not invent files; "
        "do not modify the workspace or request write access; do not include prose "
        "outside the fenced block."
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
        "You must turn the accepted plan below into reviewable change drafts.\n"
        "FIRST call `kali-ide-context_ide_read_file` for every target file. Do not\n"
        "draft a change until you have read the file in this turn.\n"
        "Preferred workflow — use the typed proposal tools:\n"
        "1. Call `kali-ide-proposals_ide_propose_edit` for each existing file. Use\n"
        "exact, uniquely matching search/replace edits; do not send whole-file JSON.\n"
        "2. Use `kali-ide-proposals_ide_propose_file` for new files,\n"
        "`kali-ide-proposals_ide_propose_delete` for deletions, and\n"
        "`kali-ide-proposals_ide_propose_rename` to move a file to a new path.\n"
        "3. Call `kali-ide-proposals_ide_list_proposals` to confirm the drafts.\n"
        "4. Do not write workspace files, run shell commands, or approve/apply anything.\n"
        "The KALI host attaches the accepted-plan provenance to your drafts.\n"
        "Fallback: only if the proposal tools are unavailable, return exactly one fenced\n"
        "code block tagged kali-change-proposal containing JSON in the schema below.\n"
        f"Accepted plan: {plan_id} (revision {revision}), {title}: {objective}\n"
        f"Plan steps: {', '.join(step_ids) or '(see plan)'}\n"
        f"Expected changed files: {', '.join(changed) or '(choose from the plan)'}\n"
        "Fallback JSON fields:\n"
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
        "Rules: proposed_content must contain the complete replacement file text; "
        "use only files within the accepted plan scope; do not include prose outside "
        "the fenced block."
    )


def ask_instruction() -> str:
    """Prompt contract for ASK mode: explain without changing anything."""
    return (
        "You are in ASK mode: answer the user's question about this project without changing anything.\n"
        "Use the read-only tools (`kali-ide-context_ide_read_file`, "
        "`kali-ide-context_ide_search_code`, `kali-ide-context_ide_diagnostics`, ...) "
        "when you need facts, and cite workspace-relative paths and line numbers.\n"
        "Do not return a kali-implementation-plan or kali-change-proposal envelope "
        "unless the user explicitly asks for a plan or a change.\n"
        "Do not request write access."
    )


def debug_instruction() -> str:
    """Prompt contract for DEBUG mode: evidence first, then a fix plan."""
    return (
        "You are in DEBUG mode: find the root cause of the reported problem, then propose a fix.\n"
        "1. Restate the symptom and gather evidence with the read-only tools "
        "(`kali-ide-context_ide_read_file`, `kali-ide-context_ide_search_code`, "
        "`kali-ide-context_ide_diagnostics`, `kali-ide-context_ide_test_results`, "
        "`kali-ide-context_ide_open_files`) before concluding.\n"
        "2. Identify the most likely root cause and the exact files/lines.\n"
        "3. After investigating, return exactly one fenced code block tagged "
        "kali-implementation-plan with the fix steps "
        "(same JSON fields as `kali_implementation_plan`).\n"
        "Hard requirement: a plan written without a tool call in this turn is rejected; "
        "use workspace-relative paths only.\n"
        "Do not modify files, run shell commands, or approve/apply anything."
    )


def review_instruction() -> str:
    """Prompt contract for REVIEW mode: findings with file/line evidence."""
    return (
        "You are in REVIEW mode: review the attached diff or files for correctness bugs, "
        "regressions, security issues and missing tests.\n"
        "Read the relevant files with `kali-ide-context_ide_read_file` to verify findings "
        "before reporting them.\n"
        "Report each finding with severity, workspace-relative file:line and a concrete "
        "rationale; say explicitly when nothing is wrong.\n"
        "Do not modify files or return a change proposal unless the user asks for one."
    )


_MODE_INSTRUCTIONS = {
    "ask": ask_instruction,
    "debug": debug_instruction,
    "review": review_instruction,
    "plan": plan_request_instruction,
}


def mode_request_instruction(mode: str) -> str:
    """Return the prompt contract for a KALI agent mode ('' when none applies)."""
    key = str(mode or "").strip().lower()
    builder = _MODE_INSTRUCTIONS.get(key)
    return builder() if builder is not None else ""
