# Mid-turn steering with /steer (Stage 31)

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

While a Kilo turn was running the composer could only queue another prompt for
after the turn finished, or cancel and manually re-describe the corrected
direction. There was no way to interrupt the running turn and hand over a
correction in one action.

## Design

- **`/steer <correction>`**: while a task is running, stores the correction,
  cancels the active turn (same path as the Stop button), and shows a steering
  note in the transcript. When the cancelled worker finishes cleaning up,
  `_cleanup_kilo_worker` routes the correction as the next prompt instead of
  dequeuing the normal queue.
- **When idle**: `/steer <text>` simply places the text in the composer and
  sends it as a normal prompt (`_handle_slash_command` returns `False`).
- **Discoverability**: added to the slash-command registry and `/help`.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/ui/widgets/chat_panel.py` | `/steer` handler, `_kilo_steer_prompt` init, help text |
| `src/aura/ui/widgets/chat_panel_kilo_completion.py` | steer hand-off in `_cleanup_kilo_worker` |
| `src/aura/ui/widgets/chat_panel_ui.py` | slash-command registry entry |
| `tests/ui/test_steer_while_running.py` | new (2 tests) |

## Verification

| Check | Result |
| --- | --- |
| `test_steer_while_running.py test_slash_autocomplete.py test_kilo_close_all.py` | 12 passed |
| Chat panel UI smoke, mode contracts, Kilo wiring suites | passed |

Note: `ruff check .` reported two pre-existing import-order issues in
`tests/ui/test_compare_with_file.py` and `tests/ui/test_dialog_rise.py` that
appeared from concurrent edits to unrelated files; the files touched by this
stage are clean.

## Limits

- Steering cancels the current turn and starts a fresh one with the correction;
  it does not inject text into an in-flight model stream.
- Queued prompts remain behind the steer prompt and run after it.
