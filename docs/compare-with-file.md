# Compare Active File With... (file picker diff)

**File → Compare with File...** and the palette command
`File: Compare Active File With...` open a file picker and diff the active
editor against the chosen file in a diff tab.

- The file picker starts at the workspace root (or the active file's folder)
  and is skipped when no file editor is active (`No file editor active`).
- The diff reuses the shared `_compare_two_files(source, path)` helper that
  also backs **Compare with Selected** from the Explorer, showing a unified
  diff with `a ↔ b` tab title and `Comparing A with B` status message, or
  `No differences between A and B.` for identical files.
- Cancelling the picker or choosing the same file leaves the workspace
  untouched; **Compare with Saved** and **Compare with Clipboard** are
  unchanged.

Tests: `tests/ui/test_compare_with_file.py` (4 passed).
