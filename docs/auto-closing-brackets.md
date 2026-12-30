# Auto Close Brackets Setting

Settings → Editor now includes **Auto close brackets and quotes**
(`editor.auto_closing_brackets`, default on). Turning it off disables
auto-pair insertion, pair skip-over, and Backspace pair deletion so typed
brackets and quotes are inserted literally.

Implementation: `CodeEditorWidget.set_auto_closing_brackets()` and the
preference wiring in EditorTabs, SettingsWorkspace, and MainWindow. Tests:
`tests/ui/test_auto_closing_brackets.py`.
