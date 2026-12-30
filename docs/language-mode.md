# Language Mode Quick Pick

The status-bar language indicator is now clickable, matching VS Code's
"Change Language Mode" picker.

## Behaviour

- Click **Plain Text** / **Python** / etc. in the status bar to choose from the
  supported language modes (plus **Plain Text** to clear the override).
- Selecting a mode applies an override to the active editor:
  - `CodeEditor.set_language_mode(language_id)` stores the override and swaps
    the Pygments lexer via `PygmentsHighlighter.set_language(alias)` so syntax
    colours update immediately.
  - The status bar label updates to the chosen mode.
- Switching tabs falls back to the mode implied by the file suffix.

## Files

- `src/aura/ui/widgets/highlighter.py` — `set_language()` / `lexer_alias()`.
- `src/aura/ui/widgets/code_editor.py` — `set_language_mode()`, `language_mode()`
  and the language-id → Pygments alias table.
- `src/aura/ui/main_window.py` — clickable `lang_label`, `_show_language_menu`,
  `_apply_language_mode`, and override-aware `_update_lang_status`.

## Tests

`tests/ui/test_language_mode.py` covers the editor override and highlighter
swap, plus the main-window status bar picker.
