# Outline Filter

The Outline view under the Explorer now has a **Filter symbols…** input.

- Typing filters by symbol name, signature or kind, case-insensitively.
- The outline count shows `visible/total` while a filter is active and the
  plain total otherwise.
- Clearing the input restores the full symbol list.

Implementation: `OutlineView._apply_filter()` in
`src/aura/ui/widgets/outline_view.py`. Tests:
`tests/ui/test_outline_filter.py`.
