# Colorize Bracket Pairs Setting

Settings → Editor now includes **Colorize bracket pairs**
(`editor.bracket_colorization`, default on). Turning it off disables the
depth-based rainbow bracket coloring in `PygmentsHighlighter`.

Also available from **View → Colorize Bracket Pairs** (checkable) and
`View: Toggle Bracket Pair Colorization` in the command palette.

Implementation: `PygmentsHighlighter.set_bracket_colors()`,
`CodeEditor.set_bracket_colorization()`, settings checkbox and MainWindow
preference propagation. Tests: `tests/ui/test_bracket_colorization_setting.py`.
