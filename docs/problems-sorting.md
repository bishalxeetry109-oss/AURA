# Problems Table Sorting

The Problems table columns are sortable by clicking a header (Severity,
Message, Source, File, Line). Sorting is temporarily disabled while rows are
filtered/repopulated and restored afterward, so filters and live diagnostics
refresh work with any active sort order.

Implementation: `ProblemsPanel` in `src/aura/ui/widgets/problems_panel.py`.
Tests: `tests/ui/test_problems_activation.py`.
