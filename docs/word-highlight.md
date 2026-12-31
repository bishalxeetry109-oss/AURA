# Word occurrence highlighting

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`_

The native editor now highlights every occurrence of the word under the
cursor in the visible viewport, matching VS Code's selection/word highlight
behaviour:

- `CodeEditorWidget.word_at_cursor()` extracts the identifier at the caret
  (empty when a selection exists).
- `_paint_word_highlights()` paints a translucent selection-coloured band
  behind matching whole-word occurrences in visible blocks, capped at 500
  matches.

Tested in `tests/ui/test_editor_vscode_features.py`.
