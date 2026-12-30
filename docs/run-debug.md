# Run and Debug — VS Code Parity

Adds VS Code's **Run and Debug** sidebar view, a working run control loop, and
gutter breakpoints on the editor.

## Sidebar view (`src/aura/ui/widgets/run_debug_panel.py`)

- **Activity rail** — new `Run and Debug` icon (play triangle SVG) between
  Source Control and Plan, opening the `debug` view in the Explorer sidebar.
- **Configuration bar** — `Run Active File in Terminal`, `Python: Current File`,
  `Node: Current File` dropdown alongside compact start/stop buttons.
- **Status line** — reflects the current session state (`No debugging session`,
  `Running <file> in terminal`).
- **Collapsible sections** — `BREAKPOINTS` (live list), `VARIABLES`,
  `WATCH`, and `CALL STACK`.
- **Breakpoints list** — grouped per file as `name:line`; double-click removes a
  breakpoint and syncs the open editor gutter.
- **Restart** — toolbar Restart button and Run ▸ Restart (`Ctrl+Shift+F5`) stop
  the active session and relaunch the last debugged file through the same
  Python/Node session.
- **Call stack navigation** — clicking a frame in CALL STACK opens that file at
  the frame's line.

## Editor integration

- Clicking the line-number gutter toggles a red breakpoint dot
  (`CodeEditorWidget.breakpoint_clicked` → `CodeEditor.toggle_breakpoint`).
- `CodeEditor.breakpoint_toggled` relays through `EditorTabs` to the Run and
  Debug panel; switching files restores that file's gutter breakpoints.
- **Run menu** gains `Start Debugging` (F5), `Stop` (Shift+F5) and
  `Toggle Breakpoint` (F9); the command palette exposes the same commands.

## Wiring

`MainWindow._start_debugging` executes the active file through the existing
integrated-terminal runner and marks the panel running; `_stop_debugging` kills
the active terminal process and resets state. Run & Debug uses the existing
terminal runner, not a DAP debug adapter — variables, watch and call-stack
sections are shell placeholders until a debug adapter backend exists.

## Tests

`tests/ui/test_run_debug_panel.py` covers controls and running state,
breakpoint add/remove/signal flow, collapsible sections, Explorer hosting the
Debug view, and editor breakpoint toggling.
