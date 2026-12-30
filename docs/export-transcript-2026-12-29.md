# `/export` saves the chat transcript (Stage 48)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## UX

Reviewing an agent session outside KALI required copying from the transcript.
`/export` now writes the visible transcript as Markdown text. With no argument
it saves to `<app data>/exports/chat-<timestamp>.md`; a path argument is
resolved relative to the workspace root (or used as-is when absolute). Empty
transcripts report "Nothing to export yet"; write errors surface in status.

## Files changed

- `src/aura/ui/widgets/chat_panel.py` — `/export` slash handler and `/help` line.
- `src/aura/ui/widgets/chat_panel_ui.py` — `_export_transcript` and autocomplete entry.
- `tests/ui/test_export_transcript.py` — export and empty-transcript tests.

## Verification

| Check | Result |
| --- | --- |
| `QT_QPA_PLATFORM=offscreen pytest tests/ui/test_export_transcript.py tests/ui/test_slash_autocomplete.py` | 10 passed |
| `python -m ruff check` on changed files | All checks passed |
