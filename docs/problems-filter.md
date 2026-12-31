# Problems Panel Filters

The Problems panel now has a toolbar with a **Filter problems** search box and
independent **Errors** / **Warnings** severity toggles.

- The text filter matches message, source, file name, or full path
  case-insensitively.
- Unchecking Errors or Warnings hides those rows; other severities (info/hint)
  remain visible while either toggle is active.
- Row activation resolves the visible row's original problem dictionary, so
  double-clicking after filtering still opens the correct file and line.
- `counts()` continues to report totals from the unfiltered row set.

Implementation: `src/aura/ui/widgets/problems_panel.py`.

Tests: `tests/ui/test_problems_filter.py` (2 passed).
