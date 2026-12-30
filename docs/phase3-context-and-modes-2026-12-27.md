# Phase 3 — Mode contracts and automatic context blocks

_Date: 2026-12-27 · Branch `main`, HEAD `2cf13abe` (no commits, pushes, resets or stashes)._

## Mode contracts (already present, verified)

`src/aura/core/agent_instructions.py` already provides `ask_instruction`,
`debug_instruction`, `review_instruction`, `plan_request_instruction` and the dispatcher
`mode_request_instruction(mode)`. `ChatPanel._apply_mode_contract()` resolves the active mode
(`ask` / `debug` / `plan` / `review`) and `chat_panel_kilo.py` prefixes it to the task prompt;
`tests/unit/test_agent_instructions.py` covers the dispatcher. No change was needed.

## Diagnostics auto-context (C-09)

- `ChatPanel._auto_diagnostics_context(raw_text)`: includes the live LSP diagnostics text
  (via the existing `_lsp_diagnostics_provider`) when the prompt mentions a problem
  (error / bug / fail / traceback / exception / crash / broken / warning / problem /
  diagnostic / "not working" / "doesn't work" / "why").
- Skipped when the user already attached a diagnostics context; provider errors are swallowed;
  capped at 4 000 chars.
- `_compose_prompt_with_attachments()` adds it as a `[diagnostics]` static block (sorted with
  other static blocks for prefix-cache reuse).

## Git context auto-block (C-10)

- New `ChatPanel.set_git_context_provider(provider)` and `_git_context_for_prompt()`, which
  skips the block when the user attached a git context.
- `MainWindow._git_context_text()` builds a compact block from the existing `GitAdapter`:
  `Branch: <name>` (+ ahead/behind), then `Uncommitted changes (N):` with up to 20 porcelain
  status rows, or `Working tree clean.`
- Wired in `MainWindow` next to the diagnostics and editor-context providers.
- Prompt block label: `[git-context]`, capped at 4 000 chars.

## Tests

`tests/ui/test_auto_context_blocks.py` (6): git block included; git block skipped when
attached or when the provider raises; diagnostics block only for problem prompts; skipped when
attached manually; diagnostics provider error is harmless; `MainWindow` wires the git provider.

## Verification

| Command | Result |
| --- | --- |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_auto_context_blocks.py tests/ui/test_chat_editor_context.py -q` | 11 passed |
| `python -m ruff check .` | All checks passed |

## Still open from the Phase 3 scope

- **C-11 attachment freshness:** attachments are still frozen snapshots with no mtime/hash
  staleness marker (labels do not always carry a file path, so this needs an explicit
  attachment metadata API).
- **C-12 overlay-aware symbol/repo-map index:** indexes still read from disk only.
- **C-16 per-turn token meter:** the strip already shows `ctx used/size` from ACP usage updates;
  a pre-send budget warning is not implemented.
