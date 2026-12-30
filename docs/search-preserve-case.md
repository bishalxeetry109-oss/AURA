# Preserve Case (search and replace)

The Search view now has a **Preserve Case** toggle (`AB`) alongside Match
Case, Whole Word and Regex.

When enabled, **Replace All** adapts each replacement to the case of the text
it replaces:

- ALL CAPS matches produce an ALL CAPS replacement.
- all-lowercase matches produce a lowercase replacement.
- Title-case matches produce a title-case replacement.
- Mixed or uncased matches keep the replacement exactly as typed.

Implementation: `apply_preserve_case()` and the `preserve_case_button` in
`src/aura/ui/widgets/search_panel.py`. Tests:
`tests/unit/test_search_preserve_case.py`.
