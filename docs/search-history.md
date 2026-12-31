# Search History

The Search view remembers the last 20 queries searched in the current session.

- Press `Up` / `Down` in the search input to cycle through previous queries.
- Repeating a query moves it to the top of the history instead of duplicating it.
- The newest 20 entries are kept; older ones fall off automatically.

Implementation: `SearchPanel._remember_search()` and `eventFilter()` in
`src/aura/ui/widgets/search_panel.py`. Tests:
`tests/ui/test_search_history.py`.
