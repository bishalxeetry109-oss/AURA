# Show Indent Guides Setting

Settings → Editor now includes **Show indent guides**
(`editor.indent_guides`, default on). Turning it off skips the vertical indent
guide painting in the editor; the preference applies to existing and newly
opened editors.

Also available from **View → Show Indent Guides** (checkable) and the command
palette as `View: Toggle Indent Guides`.

Implementation: `CodeEditorWidget.set_indent_guides()`, the `_indent_guides`
config field, settings checkbox, and MainWindow preference propagation. Tests:
`tests/ui/test_indent_guides_setting.py`.
