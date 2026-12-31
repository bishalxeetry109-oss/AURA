# Markdown preview

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/editor_tabs.py`,
`src/aura/ui/main_window.py`_

**View ▸ Open Markdown Preview** (`Ctrl+Shift+V`) opens a rendered preview tab
for the active `.md` / `.markdown` / `.mdx` file using Qt's
`QTextBrowser.setMarkdown`. The preview tab is keyed by the source path;
running the command again focuses the existing preview (even when the preview
itself is active). Typing in the source editor refreshes the preview live.

Tests: `tests/ui/test_markdown_preview.py`.
