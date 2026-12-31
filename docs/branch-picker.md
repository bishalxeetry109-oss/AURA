# Status Bar Branch Picker

Clicking the Git branch in the status bar now opens a quick-pick menu of the
repository's local branches, with the current branch checked, instead of only
jumping to the Git panel. Choosing a branch switches immediately and refreshes
the status bar and Source Control view. The menu also includes **Create New
Branch…**, which prompts for a name, creates it, and switches to it;
**Rename Current Branch…**, which prompts for the new name;
**Delete Branch…**, which lets you pick one of the other local branches; plus a
**Show Git Panel** entry at the bottom.

Implementation: `MainWindow._show_branch_picker()` and
`_switch_branch_from_status()`.
Tests: `tests/ui/test_branch_picker.py`.
