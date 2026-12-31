# Search Panel — VS Code Parity

`src/aura/ui/widgets/search_panel.py` now mirrors VS Code's Search view in the Explorer sidebar.

## Layout

- **Query row** — `Search in workspace…` field (`objectName="searchPanelBody"` wrapper, `searchBar` input) with a compact **Go** trigger. Enter also starts a search.
- **Options row** — checkable `Aa` (Match Case), `ab` (Match Whole Word), `.*` (Use Regular Expression) toggles, plus a toggle-replace button that reveals the hidden replace row. Changing an option re-runs the active query.
- **Replace row** — hidden by default; replace input + **Replace All** button.
- **Status line** — busy, result count, empty, error and invalid-regex states are styled through the `state` property (`busy`, `done`, `idle`, `warn`, `fail`).
- **Result tree** — single-column, file-grouped tree. Each file header shows the relative path and its match count, then indented child rows show `line   snippet`. Double-click opens the file at the line.

## Behaviour

- `build_search_pattern(query, case_sensitive=…, whole_word=…, regex=…)` compiles the query once; `SearchWorker` accepts the same options and emits an error for invalid regular expressions, which the panel reports instead of crashing.
- Searching again cancels the previous worker and ignores stale results through a generation token, preventing old case-insensitive hits from repopulating a new result set.
- **Replace All** uses the same options and a literal replacement (`pattern.subn(lambda _m: replacement, text)`), avoiding regex backreference surprises.

## Tests

`tests/ui/test_search_panel_design.py` covers option compilation, worker filtering, panel structure/toggle behavior, stale-result isolation, invalid-regex status, and case-sensitive replace-all. Existing `tests/ui/test_components.py::test_search_panel` public attributes remain unchanged.
