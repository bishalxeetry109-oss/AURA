# Trim Trailing Whitespace on Save

Settings → Editor now includes **Trim trailing whitespace on save**
(`editor.trim_whitespace_on_save`, default off). When enabled, saving a file
(including Save As) removes trailing spaces and tabs from every line before
optional format-on-save runs, mirroring VS Code's `files.trimTrailingWhitespace`.

Implementation: `EditorTabs.set_trim_whitespace_on_save()` and save flow in
`src/aura/ui/widgets/editor_tabs.py`, settings checkbox in
`src/aura/ui/widgets/settings_workspace.py`, config field in
`src/aura/core/config.py`. Tests:
`tests/ui/test_trim_whitespace_on_save.py`.
