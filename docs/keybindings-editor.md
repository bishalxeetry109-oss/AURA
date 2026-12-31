# Keyboard Shortcuts Editor

Adds a VS Code-style **Keyboard Shortcuts** editor with live rebinding that
persists across restarts.

## Entry points

- File → **Keyboard Shortcuts...** (`Ctrl+K, Ctrl+S`)
- Command palette → **Preferences: Open Keyboard Shortcuts**

## Dialog (`src/aura/ui/widgets/keybindings_editor.py`)

- `KeybindingsDialog` lists every main-window menu command (flattened
  recursively from the menu bar) with its current portable key chord, sorted
  alphabetically and searchable by command or shortcut.
- Double-click a row to start capture: `ShortcutCaptureEdit` reads a key chord
  (ignoring lone modifiers, Backspace/Delete clears) and shows it; **Enter** or
  **Apply** commits the new binding.
- Binding a chord already used elsewhere clears the older command's binding so
  shortcuts stay unique.
- **Reset Selected** unbinds a command.

## Persistence and application

- `AppConfig.keybindings` stores `{command_id: portable_sequence}` where the
  id is a stable slug of the command label (e.g. `save`, `run_active_file_in_terminal`).
- `MainWindow._keybinding_actions()` builds the registry from the live menu
  actions; `_apply_saved_keybindings()` restores them on startup, and
  `_set_keybinding()` updates the `QAction`, clears conflicts, saves config, and
  reports status.

## Tests

`tests/ui/test_keybindings_editor.py` covers search filtering, rebinding,
conflict clearing, capture editing, and persistence through `MainWindow`.
