# `/undo` restores the last turn checkpoint (Stage 44)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## UX

Per-turn checkpoints already existed behind the checkpoint chip bar, but there
was no typed shortcut. `/undo` now restores the newest checkpoint for the open
workspace directly from the composer, reusing `CheckpointManager.list` +
`restore_all`. No dialog is shown because the command itself is the explicit
user action; failures and the empty case report a status line.

## Files changed

- `src/aura/ui/widgets/chat_panel_ui.py` — new `_undo_last_checkpoint()` and
  `/undo` composer autocomplete entry.
- `src/aura/ui/widgets/chat_panel.py` — `/undo` slash handler and `/help` line.
- `tests/ui/test_undo_last_checkpoint.py` — restore, empty-history, and
  autocomplete tests.

## Verification

| Check | Result |
| --- | --- |
| `QT_QPA_PLATFORM=offscreen pytest tests/ui/test_undo_last_checkpoint.py tests/ui/test_slash_autocomplete.py` | 11 passed |
| `python -m ruff check` on changed files | All checks passed |
