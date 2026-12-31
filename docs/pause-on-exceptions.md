# Pause on uncaught exceptions

_Date: 2026-12-24 · Scope: `src/aura/core/node_debug_bridge.js`,
`src/aura/ui/debug_session.py`, `src/aura/ui/widgets/run_debug_panel.py`,
`src/aura/ui/main_window.py`_

The Run and Debug toolbar now has a checkable **Pause on Exceptions**
toggle (alert icon). When enabled for a Node/TypeScript session, the bridge
calls CDP `Debugger.setPauseOnExceptions` with `uncaught`; an uncaught throw
stops the session as `reason: "exception"` in the normal pause flow. The state
is passed at launch via `AURA_DEBUG_PAUSE_EXCEPTIONS` and can be changed live
through the `pause_on_exceptions` bridge command. Python sessions pass the same flag to
the bdb bridge, which pauses on exceptions raised in project frames (all
exceptions, not just uncaught ones); the live `pause_on_exceptions` command is
supported there too.

Tests: `tests/ui/test_node_debugger.py::test_node_bridge_pauses_on_uncaught_exception`,
`tests/ui/test_python_debugger.py::test_bridge_pauses_on_exception`, and the
Run/Debug panel toggle test.
