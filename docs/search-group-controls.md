# Search Results: Expand / Collapse All

The Search view options row now includes **Expand** and **Collapse** controls
for the file-grouped result tree.

- **Expand** opens every file group's match list.
- **Collapse** folds all file groups to their file headers, keeping the result
  count visible in each header.
- Search results still auto-expand when a search finishes.

Implementation: `SearchPanel.results_expand_all()` /
`results_collapse_all()` in `src/aura/ui/widgets/search_panel.py`.
Tests: `tests/ui/test_search_result_groups.py`.
