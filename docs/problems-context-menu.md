# Problems Context Menu

Right-clicking a row in the Problems panel now offers:

- **Copy Message** — copies the diagnostic message to the clipboard.
- **Copy File Path** — copies the full path of the file.

Implementation: `ProblemsPanel._show_context_menu()` and
`_copy_problem_field()` in `src/aura/ui/widgets/problems_panel.py`.
Tests: `tests/ui/test_problems_activation.py`.
