# Output Panel Toolbar

The Output view now has a VS Code-style toolbar above its channel tabs:

- **Filter** — filters the active channel's lines as you type; stored lines are
  kept so clearing the filter restores the full log. New lines arriving while a
  filter is active are only shown if they match.
- **Wrap** — toggles word wrap across all output channel widgets.
- **Copy** — copies the active channel text to the clipboard.
- **Clear** — clears the active channel (stored history and view).

Channel history is tracked per tab in `_channel_lines` while existing public
attributes (`tabs`, `output`, `problems`, `log()`) stay unchanged.

Implementation: `src/aura/ui/widgets/output_panel.py`.

Tests: `tests/ui/test_output_toolbar.py` (2 passed) plus the existing
`test_output_panel` regression test.
