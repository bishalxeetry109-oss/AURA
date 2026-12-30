# Debug console history

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/debug_console.py`_

The Debug Console expression input now records submitted expressions (up to
100, consecutive duplicates skipped). Up/Down arrows navigate the history;
moving past the newest entry clears the input.

Tests: `tests/ui/test_debug_console_history.py`.
