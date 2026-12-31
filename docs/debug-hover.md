# Debug hover tooltips

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`,
`src/aura/ui/main_window.py`_

While a debug session is paused, hovering an identifier in the native editor
now shows a `name = value` tooltip using the paused frame's locals (the same
variables shown in Run and Debug). The paused line also gets an inline
`name = value` annotation drawn after its text for identifiers that match the
paused frame locals.

- `CodeEditorWidget.set_debug_variables()` stores the paused locals and enables
  viewport mouse tracking; `mouseMoveEvent` resolves the word under the pointer
  and shows or hides a `QToolTip`.
- Main window sets the variables and paused line on every open editor in every
  editor group when a session pauses, and clears them on
  continue/step/stop/finish.
- `tests/ui/test_debug_hover.py` covers word extraction, variable handoff, and
  inline value text.
