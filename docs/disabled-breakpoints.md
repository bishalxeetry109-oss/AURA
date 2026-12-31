# Disabled breakpoints

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/run_debug_panel.py`,
`src/aura/ui/main_window.py`_

Right-clicking a breakpoint in Run and Debug now offers **Disable Breakpoint**
/ **Enable Breakpoint**, plus **Remove All Breakpoints**. Disabled breakpoints
stay in the list with an open-circle marker and `(disabled)` suffix, but are
omitted from `breakpoints_payload()` so they no longer stop execution.

`breakpoint_enabled_changed` syncs the editor gutter dots with enabled lines
and updates a live debug session's breakpoint set. Clearing breakpoints resets
disabled state as well.

Tests: `tests/ui/test_run_debug_panel.py::test_debug_panel_disable_enable_and_clear_breakpoints`.
