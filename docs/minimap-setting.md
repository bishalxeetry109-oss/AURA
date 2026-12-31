# Minimap visibility setting

The editor minimap can be hidden across every editor group and the choice now
persists between sessions.

## Behaviour

- `editor.minimap` is stored in the configuration and defaults to `true`.
- Settings → Editor → Workspace exposes a "Show minimap" checkbox.
- Changing the setting, either from the checkbox or the **View → Minimap**
  menu, updates every open editor immediately.
- Newly opened editors inherit the stored preference through
  `EditorTabs._apply_preferences`.
- Toggling from the menu saves the configuration and reports the new state in
  the status bar.

## API

- `CodeEditor.set_minimap_visible(visible)` / `CodeEditor.minimap_is_visible()`
- `EditorTabs.set_minimap_visible(visible)`
- `MainWindow._apply_minimap(visible)`
