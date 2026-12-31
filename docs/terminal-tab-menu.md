# Terminal Tab Context Menu

Right-clicking a terminal tab now opens a menu with:

- **Rename Tab…** — prompts for a custom tab name.
- **Close Others** — closes every other terminal tab, keeping the selected one.
- **Close** — closes the selected terminal tab.

Implementation: `TerminalPanel._show_tab_context_menu()`,
`_rename_tab()` and `_close_others_in()` in
`src/aura/ui/widgets/terminal_panel.py`. Tests:
`tests/ui/test_terminal_tab_menu.py`.
