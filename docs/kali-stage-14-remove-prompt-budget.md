# KALI Stage 14 — Remove the custom prompt-budget trimmer

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–13 changes remain uncommitted)

Scope: drop the last piece of KALI-side prompt processing — the token-budget
calculator and context trimmer that rewrote every prompt before handing it to
Kilo.

With the automatic context blocks gone (Stage 12), the prompt is just the
user's text plus explicit attachments. Kilo already owns model context limits
through its generated `kilo.json` (`limit.context` / `limit.output`), and
Ollama applies its own context window, so KALI's duplicate budget pass was no
longer needed.

## Removed

- `src/aura/core/agent_budget.py` (`compute_prompt_budget`, `trim_text_to_tokens`,
  `with_prompt_estimate`, `PromptBudgetError`).
- `chat_panel_kilo._fit_prompt_to_budget` and its per-send call in
  `chat_panel_kilo_task.py` (including the `_kilo_prompt_budget` state and
  trim warning line).
- Tests: `tests/unit/test_agent_budget_behaviour.py`; the budget test in
  `tests/unit/test_stage05_4_tool_calling.py`; the budget test in
  `tests/ui/test_stage05_2_reliability.py`.

## Retained

- `context_budget.py` (token estimator used elsewhere, workspace index stats,
  context sidebar summary) — unrelated to the per-send trimmer.
- `prompt_layout.assemble_prompt` (explicit attachment assembly).
- Mode contracts and the autonomous preamble.

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts` — clean.
- `tests/unit/test_stage05_4_tool_calling.py` — passed.
- `tests/ui/test_stage05_2_reliability.py` — passed.
