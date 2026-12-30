# Keyboard Activation in Search and Outline

- Pressing Enter on a Search result row opens the file at that match, matching
  double-click.
- Pressing Enter on an Outline symbol jumps to its line.

Implementation: wired `itemActivated` alongside the existing clicks in
`src/aura/ui/widgets/search_panel.py` and `outline_view.py`. Tests:
`tests/ui/test_panel_keyboard_activation.py`.
