# Close editor commands (File menu + palette)

The File menu now exposes the full VS Code close family for the focused editor
group, alongside matching command palette entries:

| Menu / Palette | Behavior |
| --- | --- |
| **Close Editor** (`Ctrl+W`) | Close the active tab in the focused group |
| **Close Other Editors** | Keep only the active tab |
| **Close Editors to the Right** | Close unpinned tabs right of the active tab |
| **Close Editors to the Left** | Close unpinned tabs left of the active tab |
| **Close Saved Editors** | Close clean, unpinned tabs |
| **Close All Editors** | Close every tab in the focused group |

Implementation: `MainWindow._close_*_editors` handlers in
`src/aura/ui/main_window.py` delegate to the existing `EditorTabs` methods
(`close_tab`, `close_others`, `close_to_right`, `close_to_left`,
`close_saved`, `close_all`), resolving the group via
`_active_editor_group()` so split groups close their own tabs.

Tests: `tests/ui/test_close_editor_commands.py` (5 passed).
