# Ctrl+Click URLs

Ctrl+Clicking a URL in the editor opens it in the system browser. The URL is
detected from `http://` / `https://` text under the pointer, with trailing
punctuation stripped and closing brackets excluded.

Implementation: `CodeEditorWidget.url_at()` and the Ctrl+Click branch of
`mousePressEvent()` in `src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_url_click.py`.
