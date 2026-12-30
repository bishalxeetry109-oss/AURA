# Close Tabs to the Left / Right

The editor tab context menu has both **Close Tabs to the Left** and
**Close Tabs to the Right**, symmetric with VS Code. Both close clean,
unpinned tabs and leave pinned tabs untouched; the selected tab remains open.

Implementation: `EditorTabs.close_to_left()` / `close_to_right()` in
`src/aura/ui/widgets/editor_tabs.py`. Tests:
`tests/ui/test_editor_toolbar.py`.
