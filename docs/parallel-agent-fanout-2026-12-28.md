# Parallel background agent fan-out (Stage 29)

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

Background agents already run in isolated git worktrees and return reviewable
change sets, but each run had to be started individually from the composer. An
agent (or user) could not dispatch several independent tasks in one action.

## Design

- **`/fanout` slash command**: splits its argument into tasks on a line that
  contains only `---` and starts one isolated background agent per task
  (up to 8). Each task gets its own worktree and change set, exactly like a
  single background run. Fewer than two tasks shows the usage hint.
- **Refactor**: `_run_prompt_in_background` now delegates to a new
  `_start_background_prompt(raw_text, with_attachments=...)` so both the
  composer Background button and fan-out share the same worktree/spawn path.
- **UI**: `/fanout` is in the slash-command autocomplete list and the `/help`
  bubble; a fan-out summary line is appended to the transcript.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/ui/widgets/chat_panel_kilo_background.py` | `_fanout_background_tasks`, `_start_background_prompt` extraction |
| `src/aura/ui/widgets/chat_panel.py` | `/fanout` handler and `/help` text |
| `src/aura/ui/widgets/chat_panel_ui.py` | slash-command registry entry |
| `tests/ui/test_background_fanout.py` | new (2 tests) |

## Verification

| Check | Result |
| --- | --- |
| `test_background_fanout.py test_background_review_handoff.py` | 4 passed |
| Slash autocomplete + panel smoke suites | 9 passed |
| Chat panel / agent mode suites | passed |
| `python -m ruff check .` | All checks passed |

## Limits

- Splitting is explicit (`---`); there is no model-driven task decomposition.
- Each fan-out arm is independent; merging results stays a manual review of
  each worktree change set.
