# Debug Console Clear Button

The Debug Console now has a **Clear** button beside the expression input that
empties the transcript (`DebugConsole.clear_output()`), matching VS Code's
clear-console action.

Implementation: `DebugConsole` in `src/aura/ui/widgets/debug_console.py`.
Tests: `tests/ui/test_debug_console_clear.py`.
