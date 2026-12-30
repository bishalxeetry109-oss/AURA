# Problems Keyboard Activation

In the Problems panel, pressing Enter on a selected row now opens the file at
that diagnostic just like double-clicking it (Qt's `cellActivated` signal is
wired to the same handler as `cellDoubleClicked`).

Implementation: `ProblemsPanel` in `src/aura/ui/widgets/problems_panel.py`.
Tests: `tests/ui/test_problems_activation.py`.
