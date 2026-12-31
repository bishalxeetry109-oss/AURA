# Auto Save

File → **Auto Save** (checkable) and the palette command `File: Toggle Auto Save`
control automatic saving for dirty, on-disk editors.

- Setting persists as `editor.auto_save` in `AppConfig`.
- When on, typing schedules a 1 second single-shot timer that saves every dirty
  editor with a path across all editor groups; a re-entrancy guard prevents
  recursive saves.
- Turning it on saves pending dirty files shortly after enabling.

Implementation: `MainWindow._set_auto_save`, `_queue_auto_save`,
`_auto_save_now` in `src/aura/ui/main_window.py`.

Tests: `tests/ui/test_auto_save.py` (2 passed).
