# Node.js debugger (CDP bridge)

_Date: 2026-12-24 · Scope: `src/aura/core/node_debug_bridge.js`,
`src/aura/core/node_debug_exit_hook.js`, `src/aura/ui/debug_session.py`,
`src/aura/ui/main_window.py`_

## Overview

Selecting **Run → Start Debugging (F5)** on a `.js` / `.mjs` / `.cjs` /
`.ts` / `.mts` / `.cts` file now starts a real Node debugging session instead
of running the file in the terminal. TypeScript relies on Node's built-in type
stripping (Node 22.18+/24); Node's inspector reports those modules by their raw
filesystem path, which the bridge now matches for breakpoints and stack frames.

```
IDE (NodeDebugSession → same protocol as Python)
  └─ node node_debug_bridge.js <script>
        ├─ node --inspect-brk=0 --require node_debug_exit_hook.js <script>
        └─ WebSocket → Chrome DevTools Protocol
              Debugger.paused / Runtime.getProperties / evaluateOnCallFrame
```

The bridge speaks the same line-delimited JSON sentinel protocol as the Python
bridge, so the Run and Debug panel, WATCH, conditional breakpoints, Debug
Console, debug console input and breakpoint syncing all work unchanged.

## Capabilities

- Breakpoints via `Debugger.setBreakpointByUrl` (with conditions), updated live.
- Continue (`F5` when paused), Step Over (`F10`), Step Into (`F11`),
  Step Out (`Shift+F11`), Stop (`Shift+F5`).
- Call stack (file URLs and raw TypeScript module paths mapped through the
  `Debugger.scriptParsed` cache, with inline source maps decoded for
  transform-mode TypeScript and transpiled JS),
  breakpoints mapped through source maps and re-bound to the loaded script id,
  local/module/block `VARIABLES`, WATCH and expression evaluation from the
  Debug Console.
- Program stdout/stderr forwarded to the Debug Console channel.
- Interactive stdin via the Debug Console while running (socket protocol frees
  the child's stdin, same as the Python bridge).
- `node_debug_exit_hook.js` preloads a `beforeExit → process.exit` hook so the
  child terminates promptly after the script finishes even with an attached
  inspector.

## Tests

`tests/ui/test_node_debugger.py` (4 passed, skipped when `node` is not on PATH):

- breakpoint hit on line 3, `variables.total == "5"`, `evaluate("total") == "5"`,
  program output `answer 5`, exit code 0;
- interactive `readline` input answered from the IDE side;
- TypeScript breakpoint on line 3, `variables.total == "9"`, evaluated `9`, output
  `ts-answer 9`, exit code 0.
- Enum/transform TypeScript breakpoint mapped back to the original line, local
  `value == "1"`, evaluated `1`, output `enum-ts 1`, exit code 0.

## Known limits

- Node debugging relies on the global `WebSocket` (Node 22+).
- TypeScript uses Node's native type stripping plus
  `--experimental-transform-types` when available (enums, namespaces,
  parameter properties). `.tsx` files and projects with a local `node_modules/tsx`
  use Node's `--import tsx` loader. `tsconfig` path aliases and `ts-node` are
  not wired into the bridge yet. Inline source maps are decoded by the bridge
  to map breakpoints and stack lines back to original TypeScript/TSX.
