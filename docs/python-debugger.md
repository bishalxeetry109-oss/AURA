# Python debugger (stdio JSON bridge)

_Date: 2026-12-24 · Scope: `src/aura/core/py_debug_bridge.py`,
`src/aura/ui/debug_session.py`, `src/aura/ui/widgets/run_debug_panel.py`,
`src/aura/ui/main_window.py`_

## Overview

The Run and Debug view now drives a real Python debugging session instead of
running the file in the terminal. The debugger is a lightweight stdio JSON
bridge over `bdb` (no `debugpy` dependency):

```
IDE (PythonDebugSession, QProcess)
  └─ python -u -m aura.core.py_debug_bridge <script>
        └─ Bdb subclass (breakpoints, step, stack, locals, evaluation)
              ↕ newline-delimited JSON prefixed with @@AURA_DEBUG@@
               program stdout is forwarded unchanged
```

## Protocol

The IDE opens a loopback TCP server (`QTcpServer`) for commands and passes
the port as `AURA_DEBUG_PORT`; the bridge connects to it, freeing the child's
stdin for the debugged program's own input (`input()`). When no port is set
(tests / direct CLI use), commands fall back to stdin.

IDE → bridge (one JSON object per line):

| cmd | effect |
| --- | --- |
| `continue` | resume until the next breakpoint |
| `next` | step over |
| `step` | step into |
| `return` | step out |
| `evaluate` + `expression` | evaluate in the paused frame |
| `breakpoints` + `breakpoints` | replace the breakpoint map live |
| `quit` | end the session |

Bridge → IDE (`@@AURA_DEBUG@@{...}` lines on stdout):

- `started` `{file}`
- `stopped` `{reason, frames, variables}`
- `evaluated` `{ok, value}`
- `finished` `{exit}`

## Behaviour

- Breakpoints are seeded from `AURA_DEBUG_BREAKPOINTS` (JSON path → lines) and
  can be added/removed while a session is running from the gutter, F9 or the
  Breakpoints list.
- Stepping limits itself to files under `AURA_DEBUG_ROOTS` (the workspace
  roots, or the script's folder) so library code is stepped over.
- On stop, the IDE opens the file at the paused line, fills **VARIABLES** and
  **CALL STACK**, and enables **Continue (F5)**, **Step Over (F10)**,
  **Step Into (F11)** and **Step Out (Shift+F11)**.
- **WATCH**: type an expression into the input under WATCH and press Enter.
  It is evaluated on every pause (and immediately when added while paused);
  results appear inline as `expr = value`. Double-click an entry to remove it.
- **Conditional breakpoints**: right-click a breakpoint → **Edit Condition…**
  and enter a Python expression. The bridge evaluates it at that line and only
  pauses when it is truthy; the condition shows in the Breakpoints list and
  updates live while debugging.
- **Interactive program input**: while the program is running (not paused),
  lines typed into the Debug Console input are written to the program's stdin,
  so `input()` prompts can be answered. While paused the same input evaluates
  Python expressions in the paused frame.
- Program output, evaluation results and session messages go to the
  **Debug Console** channel in the Output panel, and to a dedicated
  **Debug Console** bottom-panel tab (`DebugConsole` widget) that also has a
  read-only transcript plus an expression input; Enter evaluates the entered
  expression against the paused frame and prints the result.
- Non-Python files keep the previous terminal-run behaviour.

## Tests

- `tests/ui/test_python_debugger.py` (7 passed): debug-panel paused state,
  WATCH add/update/remove, conditional breakpoint payload, Debug Console
  submission, and real bridge subprocesses hitting plain/conditional
  breakpoints, answering `input()` over the TCP command channel, evaluating
  `total`, and exiting cleanly.
- `tests/ui/test_run_debug_panel.py` (5 passed).

## Known limits

- Node debugging uses a separate CDP bridge — see `docs/node-debugger.md`.
- `input()` prompts have no trailing newline, so the prompt text can appear
  merged with the next line of program output in the console.
