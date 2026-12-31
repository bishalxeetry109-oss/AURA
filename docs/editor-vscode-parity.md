# Editor VS Code parity: minimap, folding, bracket match, indent guides

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`,
`src/aura/ui/main_window.py`, `src/aura/ui/theme/qss/clean.py`_

## What changed

### Minimap (`CodeMinimap`)

The minimap used to draw one 1 px row per document line, so on a large file
thousands of 1 px bars merged into a solid grey block. It is now a density
map that always fits the dock height:

- Short documents keep a readable 3 px line rhythm.
- Long documents are bucketed into one row per pixel. Each bucket is rendered
  from the average leading indentation (x offset) and average code width, so
  the silhouette shows indentation structure instead of a uniform fill.
- The viewport overlay is computed from the scroll bar fraction, stays clamped
  inside the widget, and fills the whole minimap when the file does not scroll.
- Click-to-jump, drag-to-scroll and wheel scrolling are unchanged.

### Code folding

- Fold regions are derived from indentation: any line whose next non-blank
  line is more indented opens a region ending at the last more-indented line.
  This covers Python blocks and brace-style indentation and nests naturally.
- The gutter shows a fold chevron beside every foldable line. Clicking the
  chevron toggles the fold; clicking elsewhere in the gutter still toggles a
  breakpoint.
- Folded regions hide their body blocks via `QTextBlock.setVisible` and draw a
  small chip after the header line. The caret is moved to the header if it was
  inside the region, and keyboard navigation skips hidden blocks.
- `Ctrl+Shift+[` folds and `Ctrl+Shift+]` unfolds the enclosing region at the
  caret (`fold_at_cursor`).

### Bracket matching

When the caret is next to one of `()[]{}`, the matching pair is located
(quote-agnostic depth scan) and both brackets are boxed with an accent outline
painted over the editor surface.

### Indent guides

Subtle 1 px vertical guides are painted at every active indentation level of
each visible block, before the text so they never obscure it.

### Context menu and status bar

- The editor context menu adds **Go to Definition** and **Toggle Line
  Comment** along with the standard edit actions and Agent Actions.
- The status-bar `Ln / Col` indicator is a focusable button that opens Go to
  Line (Ctrl+G).

### Icon path fix

`theme/qss/clean.py` resolved `icons_dir` as `theme/assets/icons`, but the
icons live in `ui/assets/icons`. Menu check marks, combo chevrons, spin arrows
and the tab close icon were therefore missing in the Clean Lightweight layer.
The path now resolves to the real folder, and all generated QSS `url(...)`
entries exist on disk.

## Tests

`tests/ui/test_editor_vscode_features.py` (6 passed):

- indent-derived fold regions, nested folds and toggle
- caret parking when a hidden region is folded
- `fold_at_cursor` and the `Ctrl+Shift+[` / `Ctrl+Shift+]` path
- bracket match positions
- minimap render fits the dock and viewport rect stays in bounds
- editor exposes the VS Code action methods

## Round 2 — Sticky scroll, rename, format

- **Sticky scroll**: when the top visible line is inside an indentation scope,
  the enclosing header(s) are painted as pinned bars at the top of the
  viewport (outer scope first, up to two levels). Controlled by
  `editor.sticky_scroll` (default on), a View menu checkable toggle and the
  command palette; applied to every editor group.
- **Rename Symbol (F2)**: renames the identifier under the caret across the
  active document with whole-word matching in one undo step, and refreshes the
  editor. Available from the context menu, the Edit menu and the palette.
- **Format Document (Shift+Alt+F)**: trims trailing whitespace, collapses
  trailing blank lines and guarantees a final newline in one undo step.
  Available from the context menu, the Edit menu and the palette.

## Round 3 — Multi-cursor, full Python formatting, sticky click

- **Multi-cursor editing**: Alt+Click adds a cursor, Ctrl+D selects the word
  under the caret and adds the next occurrence. Typing, Enter, Backspace and
  Delete apply to every cursor/selection in one edit block, Esc or a plain
  click collapses back to a single cursor. Extra cursors and selections are
  painted with an accent caret/selection overlay.
- **Format Document**: Python files are now formatted through `ruff format`
  when the `ruff` CLI is available (via stdin, 15 s timeout), with the light
  trailing-whitespace/newline fallback for other languages or when ruff is
  absent.
- **Sticky scroll click-to-jump**: clicking a pinned sticky header moves the
  cursor to that scope's header line.

## Round 4 — Cursor stack, JSON format, tab polish

- **Add Cursor Above / Below** (`Ctrl+Alt+Up` / `Ctrl+Alt+Down`): adds a cursor
  at the same column on the adjacent line relative to the top/bottom cursor;
  available in the Selection menu and command palette.
- **Select All Occurrences** (`Ctrl+Shift+L`): selects the word under the
  caret and mirrors every other occurrence as an extra selection.
- **JSON formatting**: `.json` files are re-indented with `json.dumps` using the
  active tab width (falls back to the light trim if the JSON is invalid).
- **Editor tab polish**: middle-click closes a tab, and the tab context menu
  now has **Reveal in Explorer** (opens the Explorer and reveals the file).

## Round 5 — Column cursors, open-editor rename, Prettier

- **Column cursors** (Alt+drag): see Round 7 — Alt+drag now creates a true
  rectangular box selection; the underlying column-cursor primitive remains
  available via `_set_box_cursors`.
- **Rename across open editors**: `Rename Symbol` (F2) now also updates the
  same identifier in the other open tabs of the active editor group in one
  pass, in addition to the active file.
- **Other formatters**: `.js/.jsx/.ts/.tsx/.css/.scss/.html/.md` files run
  through `prettier` when the CLI is on PATH, falling back to the light trim.
  Python still uses `ruff format`; JSON uses `json.dumps`.

## Round 6 — Workspace rename with preview

- New core module `src/aura/core/workspace_rename.py` finds whole-word
  identifier occurrences across every workspace root (skipping VCS/build/hidden
  dirs, non-text suffixes, files over 1 MB) and rewrites them preserving line
  endings.
- **Edit → Rename Symbol in Workspace…** (and command palette) prompts for the
  new name, shows a preview dialog listing the affected files and occurrence
  counts, then applies the rename to disk and updates all open editor buffers
  without marking clean tabs dirty. Tab renames continue to work via F2.
- Tests: `tests/unit/test_workspace_rename.py` (3 passed) and
  `tests/ui/test_editor_vscode_features.py` (16 passed).

## Round 7 — Rectangular box selection

- **Alt+Click** adds an extra cursor at the click point (the primary cursor
  stays put); drag past a small threshold while holding Alt to form the box
  selection instead.
- **Alt+drag** now creates a true rectangular box selection: translucent
  accent rectangle spanning the dragged lines and columns.
- Typing or Enter replaces the box contents on every selected line in one
  undo step; Backspace/Delete removes the box column (or one character per
  line for a zero-width box); Ctrl+C copies the column text; Ctrl+X copies and
  cuts; Esc or a plain click clears the selection.
- Tests: `tests/ui/test_editor_vscode_features.py` (18 passed).

Remaining editor gap: a full debug adapter.
