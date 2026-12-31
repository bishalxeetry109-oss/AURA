# Insert Final Newline on Save

Settings → Editor now includes **Insert final newline on save**
(`editor.insert_final_newline_on_save`, default off). When enabled, Save and
Save As append a single trailing newline if the file does not already end with
one, after trimming/formatting — mirroring VS Code's `files.insertFinalNewline`.

Implementation: `CodeEditor.ensure_final_newline()` and the save flow in
`EditorTabs`, with the config field in `src/aura/core/config.py` and checkbox
in Settings. Tests: `tests/ui/test_final_newline_on_save.py`.
