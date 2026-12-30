# Terminal Command History

Pressing `Up` / `Down` in a terminal session's command input walks through the
commands run in that session.

- `Up` starts at the most recent command and steps backwards; `Down` steps
  forward.
- Editing the input resets the history cursor.
- `cd` commands are recorded now as well (they previously returned before
  the command was appended to history).

Implementation: `_TerminalSessionWidget.eventFilter()` and `_run_command()` in
`src/aura/ui/widgets/terminal_panel.py`. Tests:
`tests/ui/test_terminal_history.py`.
