# Explorer sort order — name / type / modified

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/project_explorer.py`, `src/aura/core/config.py`, `src/aura/ui/main_window.py`_

VS Code-style explorer ordering via a small sort control in the explorer
toolbar.

## Behaviour

- A `⇅` sort button in the Files toolbar opens a menu with **Name**, **Type**
  and **Modified** (checkable, the current order is ticked).
- `_ExplorerProxyModel.lessThan` keeps directories first and then sorts:
  - **Name** — case-insensitive file name (default).
  - **Type** — by file extension (`md`, `py`, `txt`, …), name as tie-breaker.
  - **Modified** — newest first by modification time.
- The chosen order is persisted as `sidebar.sort_order` (`"name"` default) via
  the `sort_order_changed` signal and restored in `_apply_shell_sizes` on
  launch, so the tree opens with the same ordering.

## Tests

`tests/ui/test_explorer_sort.py` — directory-first ordering for name, type
and modified on a controlled fixture, the announcement signal, and
`MainWindow` persisting the choice to the config.
