# Premium 3D preview-tab slab

_Date: 2026-12-28 · Scope: `src/aura/ui/widgets/editor_tabs.py`,
`tests/ui/test_preview_tab_slab.py`_

## 1. Why the preview tab needed a material

Preview tabs are provisional: clicking a file in the Explorer previews it in
a temporary tab until the tab is promoted or replaced. The editor already
dimmed the preview label and added a "Preview tab" tooltip, but visually the
tab still looked identical to its neighbours.

In the tab strip, inactive tabs read as recessed slabs and the active tab
carries an accent underglow. The preview tab now has its own material state
inside that same grammar: a **raised provisional card** with a dashed accent
rim, slightly lifted above the inactive row.

## 2. What shipped

- `_DepthTabBar` keeps a `_preview_indices` set with `set_preview_indices()` /
  `preview_indices()`.
- `_paint_tab_slabs()` now paints preview tabs even when they are active:
  - resting lift `0.55` (vs `0.0` inactive, `1.0` hover);
  - the usual slab face and specular lip;
  - a dashed accent outline (`2.6, 2.0` dash) marking the tab as provisional;
  - the outline brightens on hover.
- `EditorTabs` mirrors `_preview_editor` onto the tab bar through
  `_sync_preview_tabs()`, called on title updates, current-tab changes, tab
  close and promotion — so index shifts after insert/replace stay correct.

![Preview tab slab — inactive and active](screenshots/preview-tab-slab.png)

## 3. Verification

- `tests/ui/test_preview_tab_slab.py` (4 tests): preview-index tracking, the
  painted slab differs from a plain tab, an active preview stays lifted, and
  `EditorTabs` mirrors promote/replace correctly.
- Tab/pointer/theme suites remain green; `ruff check` is clean.
