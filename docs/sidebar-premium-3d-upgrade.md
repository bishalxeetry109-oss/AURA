# Sidebar analysis and premium 3D upgrade

_Date: 2026-12-25 · Scope: `src/aura/ui/main_window.py`,
`src/aura/ui/widgets/sidebar_3d.py`, `sessions_sidebar.py`, `explorer_panel.py`,
`src/aura/ui/theme/qss/sidebar3d.py`, `theme/qss/base.py`_

## 1. Sidebar anatomy (before this pass)

The shell's sidebar is pure Qt widgets + QSS. It has three physical surfaces:

```
QMainWindow
├─ navRail (48px left QToolBar)        14 activity + utility buttons
├─ dock_explorer (left QDockWidget)    ExplorerPanel
│    ├─ project selector card          project name + folder chevron
│    ├─ view switcher pills            Files / Search / Git / Run / Extensions / Plan
│    ├─ filter + action bars           filter well, new/open/refresh/collapse
│    ├─ QTreeView#explorerTree         floating file rows
│    └─ Open Editors / Outline / Git / Search / Plan sections
└─ session sidebar (agent dock)        SessionsSidebar
     ├─ "Chats" header + count badge
     ├─ "+ New chat" CTA + chat search well
     ├─ grouped SessionRow cards       Today / Yesterday / Previous 7 days / Earlier
     └─ footer: version, export, import, clear
```

What the audit found:

| Surface | Before | Gap |
| --- | --- | --- |
| Activity rail | Flat 40px icon buttons in a QSS gradient column | No bevel, no depth read, active state was a flat accent wash |
| Project selector | Flat QSS frame | Read as a label, not a clickable card |
| Session rows | Flat tinted rows (`#sessionRow` QSS) | No shadow, no elevation, hover/active looked the same weight |
| New chat CTA | Neutral surface button | No primary emphasis, no press depth |
| View switcher pills | Flat accent fill when checked | No raised glass body |
| Inputs (search/filter) | Flat bordered line edits | No recessed well, no focus halo |
| Tree rows | Thin flat hover/selected fills | No floating pill tiles |
| Badges / tool buttons | Flat borders | No specular lip or bevel |

## 2. Design language — "sculpted glass"

Every sidebar object is painted as a physical tile built from six layers, in
this order:

1. **Ambient shadow** — stacked translucent rounded rectangles below the slab
   (grows and deepens on hover).
2. **Accent halo** — radial/rounded glow for active items and hover lift.
3. **Glass body** — top-lit vertical gradient (lighter top, darker bottom,
   accent-tinted when active; pressed state flips to a recessed gradient).
4. **Gloss lobe** — a lighter upper half inside the glass.
5. **Moving sheen** — a clipped diagonal highlight that sweeps across on hover.
6. **Bevel** — 1px accent/hairline border, centered specular top lip and a
   shaded bottom bevel.

All colours come from the active theme tokens (`sidebar`, `surface`, `border`,
`accent`, `accent_soft`), with a light-theme branch so the same painter reads
as white porcelain glass in `light` and dark smoked glass in `dark`/`cursor`/
`cyber`/`aurora`.

## 3. What shipped

### 3.1 `widgets/sidebar_3d.py` (new)

- `paint_glass_slab(painter, rect, tokens, radius, lift, active, pressed,
  sheen, glow, accent)` — the reusable six-layer slab painter; returns the body
  rect it drew for indicator overlays.
- `paint_accent_bar(...)` — glowing active-item indicator bar.
- `RailButton3D(QToolButton)` — activity-rail tile:
  - eased hover lift (170ms) + sheen sweep (420ms), both `QVariantAnimation`;
  - icon lifts 0.8px on hover with an embossed drop copy underneath;
  - checked state gets accent body, halo, accent indicator bar and an
    accent-tinted `nav_*` icon from the icon pack (falls back to the button
    icon / glyph when the asset is missing);
  - keyboard focus ring; pressed sink; `railButton` object name and all
    existing tooltips/click/toggle semantics preserved.

### 3.2 Activity rail wiring (`main_window.py`)

`_build_rail` now instantiates `RailButton3D` for every rail button (views,
workspaces, actions). No API, object names, signals or tests changed.

### 3.3 Session cards (`sessions_sidebar.py`)

`SessionRow` now paints itself with `paint_glass_slab`:

- idle: raised dark glass card with shadow, gloss and top specular;
- hover: eased lift + moving sheen (pin/more buttons still reveal as before);
- active: accent gradient body, halo and glowing left indicator bar;
- the old `sessionAccent` frame is kept for API/tests but painted transparent.

### 3.4 Project selector (`explorer_panel.py`)

`_ClickableFrame` paints a raised 3D slab with hover lift, sheen sweep and a
focus glow; the QSS frame background is neutralized so only the painted card
shows.

### 3.5 Explorer tree rows (`project_explorer.py`)

`_ExplorerItemDelegate.paint` now paints selected and hovered file rows with
`paint_glass_slab` instead of a flat rounded fill: selected rows get an accent
gradient body with glow, hovered rows get a lifted glass tile with a static
sheen, and the row height/density remains the VS Code 24px metric.

### 3.6 Collapsible session groups (`sessions_sidebar.py`)

`SessionsSidebar` builds each date group through a new `SessionGroup` widget:

- clickable `_GroupHeader` with a chevron, group label and row count badge
  (keyboard focusable, Enter/Space toggles);
- body collapse/expand animates `maximumHeight` over 190 ms with an out-cubic
  ease, then releases the constraint;
- collapse state is remembered in `SessionsSidebar._collapsed_groups` across
  rebuilds/searches for the thread's lifetime;
- a compact Collapse all / Expand all toggle (`sessionsCollapseButton`) sits
  in the Chats header next to the count, flips its tooltip/icon with state,
  and saves through the same `state_changed` path.

### 3.7 Scrollable sessions list with sticky group headers

- The session list is now a borderless `QScrollArea` (`sessionsScroll`) with
  a resizable content widget, so long histories scroll instead of clipping.
- `_StickyGroupHeader` is pinned to the top of the viewport while its group's
  real header is scrolled out: it mirrors the group title, chevron and count,
  stays opaque with a beveled glass bar, and clicking it collapses/expands the
  pinned group.
- Visibility/geometry recompute on scroll (`valueChanged`), resize, rebuild,
  and group toggle.

### 3.8 Session minimap (`sessions_sidebar.py`)

`SessionsMinimap` is a 12px painted overview rail beside the session list,
visible only when the list overflows:

- group ticks (brighter) and row ticks (fainter), with the active chat tick
  tinted accent;
- a glowing viewport thumb sized to the visible fraction;
- click or drag anywhere on the rail jumps the scroll position proportionally.

### 3.9 Persisted sessions rail state (`config.py`, `main_window.py`)

`SidebarState` gained `sessions_collapsed_groups` and
`sessions_minimap_visible`. `MainWindow._apply_shell_sizes` restores them on
startup, `_save_sidebar_state` writes them on close, and
`_persist_sessions_sidebar_state` also saves immediately whenever the rail
emits `state_changed` (group toggle or minimap toggle).

### 3.10 Open Editors, Outline and Search result rows

- `_OpenEditorRow` in `open_editors.py` is now a painted 3D card: active tabs
  get the accent glass body, hovering lifts the row with a sheen sweep, and the
  dirty dot / close button stay on top of the slab.
- Outline and Search result list rows use the same raised pill grammar in the
  sidebar QSS layer (gradient hover, accent selection, bevel borders).

### 3.11 Search and Source Control panes

- Search: option toggles become raised glass pills with accent checked state,
  include/exclude filters are recessed wells, and Go uses the raised button style.
- Source Control: `gitCommitBox` is a raised glass card, commit/branch inputs
  are recessed wells, branch combos are beveled pills, and `flatTree` change
  rows are floating rounded tiles with gradient hover and accent selection.

### 3.12 Extensions view

- `ExtensionCard` in `extensions_view.py` paints a raised 3D glass card with
  hover lift, sheen sweep and accent halo; Install/Enable buttons, badges,
  search well and refresh button follow the same glass grammar.

### 3.13 Settings navigation rail

`_SettingsNavDelegate` in `settings_workspace.py` paints each Settings nav
entry as a raised 3D glass pill: selected items get the accent body and glow,
hovered items lift with a sheen, and the text elides inside the pill.

### 3.14 Agent sidebar header toggles

The chat header's sidebar/plan toggles (`kali-strip-btn`) now render as
beveled glass pills with a raised hover, pressed sink and accent checked state,
matching the rail and session cards. Buttons inside the composer keep their
own distinct style.

### 3.15 Command palette and quick-open rows

`_PaletteRow` in `command_palette.py` now paints a raised 3D selection card:
the current row gets the accent glass body, halo and an accent indicator bar,
hovered rows lift with a sheen sweep, and `_FloatingPalette._sync_row_states`
keeps the painted selection in sync with keyboard navigation and clicks.

### 3.16 Plan sidebar step cards

`_PlanStepCard` in `plan_panel.py` paints each plan step as a 3D glass card:
pending = idle glass, in-progress = accent body, completed = success accent,
failed = error accent, all with hover lift and sheen. The progress bar uses a
recessed track with an accent-gradient chunk.

### 3.17 Keyboard accessibility

- Session cards are focusable (`StrongFocus`) with accessible names showing
  the session title and metadata; Enter/Space opens the chat, and the focused
  card shows an accent focus ring.
- Open Editor cards are focusable with accessible names; Enter/Space activates
  the tab, Delete/Backspace closes it, and the focused card shows a focus ring.

### 3.18 Animated dock widths

`MainWindow._animate_dock_width` tweens the Explorer/agent dock width with
`resizeDocks` over an out-cubic ease when the agent sidebar expands to show
Chats/Plan (220 ms) or restores to its normal width (180 ms). Reduced motion
or a hidden window falls back to the instant width change. This closes the
"width animation" item from the original sidebar plan.

### 3.19 Token cleanup

The painted sidebar components resolve every colour through theme tokens
(`accent`, `surface`, `sidebar`, `border`, `text*`, `success`, `error`); the
only literal hex values left are fallbacks used when a token is missing.
Extensions icons now tint with `muted_color()` instead of a hard-coded grey.
The legacy `ContextSidebar` is no longer part of the shell layout but is kept
as an API because tests cover its content API.

### 3.20 `theme/qss/sidebar3d.py` (new layer)

Appended to `build_qss` after the glass/components layers (only when glass is
enabled, before density), so it is the final word on sidebar chrome:

- view-switcher pills with raised glass, pressed sink and accent checked state;
- recessed inputs with inner-shadow wells and accent focus border;
- explorer tree rows as rounded floating pills with lit hover/selected states;
- action/tool/session buttons with specular tops and shade bottoms;
- primary gradient `+ New chat` CTA with press depth; empty-action gradient;
- count/editing badges with bevel; slimmer luminous sidebar scrollbars;
- raised plan-sidebar step cards.

## 4. Verification

| Check | Result |
| --- | --- |
| `python -m pytest tests/ui/test_sidebar_premium_3d.py -q` | 18 passed |
| `python -m pytest tests/ui -q` (full UI regression) | 654 passed |
| `python -m pytest tests/ui/test_command_palette.py -q` | 4 passed |
| `python -m pytest tests/ui/test_sessions_sidebar.py -q` | 4 passed |
| `python -m pytest tests/ui/test_sidebar_upgrade.py tests/ui/test_glass_3d_upgrade.py tests/ui/test_render_smoke.py tests/ui/test_ui18_design_language.py tests/ui/test_explorer_tree_visuals.py tests/ui/test_search_panel_design.py tests/ui/test_kali_theme.py -q` | 41 passed |
| `python -m pytest tests/ui/test_explorer_tree_visuals.py -q` (after delegate change) | 2 passed |
| `python -m ruff check <changed files>` | clean |
| QSS brace balance across dark/light/aurora/cyber/cursor | balanced |
| Offscreen renders | `docs/screenshots/sidebar-premium-3d-dark.png`, `sidebar-premium-3d-light.png`, `sidebar-premium-3d-sessions.png`, `sidebar-premium-3d-session-groups.png`, `sidebar-premium-3d-sticky-header.png`, `sidebar-premium-3d-minimap.png`, `sidebar-premium-3d-open-editors.png`, `sidebar-premium-3d-explorer-tree.png`, `sidebar-premium-3d-search-pane.png`, `sidebar-premium-3d-git-pane.png`, `sidebar-premium-3d-extensions-pane.png`, `sidebar-premium-3d-settings-nav.png`, `sidebar-premium-3d-command-palette.png`, `sidebar-premium-3d-plan.png` |
| Theme reference | `docs/sidebar-theme-reference.md` + `screenshots/sidebar-themes-reference.png` |

## 5. Follow-ups (not in scope)

None — the sidebar premium 3D pass and its companion surfaces are complete.
