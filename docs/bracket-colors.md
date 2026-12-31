# Bracket pair colorization

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/highlighter.py`_

`PygmentsHighlighter` now colors `()`, `[]` and `{}` by nesting depth using a
VS Code-style cyclic palette (`BRACKET_COLORS`). Depth persists across blocks
via the highlighter block state, and brackets inside strings/comments are
skipped so they keep their literal/comment colors.

Tests: `tests/ui/test_bracket_colors.py`.
