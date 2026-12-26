# Premium 3D workspace pages — analysis and upgrade

_Date: 2026-12-25 · Scope: `src/aura/ui/widgets/premium_pages.py`, `widgets/page_header.py`, `widgets/local_models_panel.py`, `widgets/session_history.py`, `widgets/settings_workspace.py`, `theme/qss/pages.py`, `main_window.py`, `tests/ui/test_premium_pages.py`_

## 1. Page-by-page audit

The shell, welcome hero, editor plane, agent dock, activity rail and dock
panels already carried the Luminous Depth / Aurora Glass language. The four
full-page workspace views (Settings, Local Models, Saved Chat Sessions,
Project Intelligence) were the last flat surfaces:

| Page | Before | After |
| --- | --- | --- |
| **Welcome / Editor** | 3D orb, parallax shards, glass cards, live aurora | unchanged (already premium) |
| **Project Intelligence** | Isometric 3D module map with glass toolbar | unchanged (already 3D) |
| **Settings** | Flat `PageHeader` text, flat `settingsCard` frame with drop-in form controls | Animated aurora hero with extruded gear emblem and gradient title; glass category emblem + gradient heading per section; each settings group lives in a sculpted `GlassSection` slab |
| **Local Models** | Native `QGroupBox` groups rendered light-grey in the dark theme (stale widget palette) and flat list rows | Animated aurora hero, five `GlassSection` cards (runtime, installed models, download, recommendations, Kilo rules & MCP, activity log), model rows painted as 3D glass cards with extruded icon tiles |
| **Saved Chat Sessions** | Flat header, plain `QListWidget` text rows, plain text empty state | Animated aurora hero, glass stat pills (Active / Pinned / Archived), session cards painted by `SessionCardDelegate` with extruded chat tile, hover lift and sheen, Pinned/Active chips, animated `EmptyStage` with a primary "Start a new session" action |
| **Dock panels** (Explorer, Search, Source Control, Problems, Output, Terminal, Extensions, Agent) | already upgraded in earlier passes with `DepthEmptyState`, `StarterTile`, `HoloMark` | unchanged |

## 2. What shipped

### 2.1 Shared premium page surfaces (`widgets/premium_pages.py`)

- **`AuroraEmblem`** — extruded glass badge with an icon glyph, tilted orbit
  ring and moon, ground shadow, lit front face, crown highlight and a moving
  glint. One recipe across page heroes, settings categories and empty stages.
- **`GradientTextLabel`** — display label whose text is filled with the
  palette aurora gradient (light theme uses dark ink → accent).
- **`PageHeader`** (re-exported from `widgets/page_header.py`) — animated
  aurora stage band: glass slab, violet/cyan aurora wash, perspective floor
  lines, slow diagonal specular pass, parallax light following the pointer,
  lit underline, emblem, gradient title and action cluster. Keeps the legacy
  `pageHeader` object name, `title_label`, `subtitle_label`, `actions_layout`
  and `add_action` API.
- **`GlassSection`** — sculpted glass card with a static extruded icon tile,
  title/subtitle and a `body_layout` for content (replaces `QGroupBox` on the
  Models page and the flat `settingsCard` frame in Settings).
- **`StatPill`** — compact glass stat tile (accent bar, caption, value).
- **`EmptyStage`** — animated emblem + title + guidance + centered action,
  used for the session-history empty state.
- **`SessionCardDelegate` / `ModelRowDelegate` / `GlassListDelegate`** —
  painted row cards: layered slab, hover lift + sheen, selected accent rim,
  extruded icon tile, elided title/detail and flag chips. `GlassListDelegate`
  is the compact two-line variant used by the recommendation, rules, MCP
  server and skills lists in the Models page and Model Settings dialog.

All animation stops when hidden and respects reduced motion
(`PageHeader.set_animated`, `AuroraEmblem.set_animated`,
`EmptyStage.set_animated`), driven from `MainWindow._apply_theme` along with
the theme tokens (`apply_tokens`).

### 2.2 Theme fixes

- `QScrollArea` / page bodies on the Models page now paint transparent instead
  of inheriting a stale light widget palette — the page renders dark in dark
  themes and light in the light theme.
- `GlassSection`, `AuroraEmblem`, `GradientTextLabel` and `StatPill` default
  to the live `active_tokens()` palette, so theme changes re-tint every page
  without extra wiring.
- New QSS rules in `theme/qss/pages.py` for `glassSection`, `statPill`,
  `emptyStage`, the models scroll area, and the transparent history list
  (the delegate owns the card visuals).

### 2.3 Welcome hero recent sessions

The empty-editor hero now shows a **RECENT SESSIONS** strip under the action
grid: up to four glass chips (clock icon, session title) filled from the
workspace session store, newest first, skipping archived and empty drafts.
Clicking a chip resumes the chat through the existing session-open flow.
`RecentChip` gained `icon_name` / `label` / `payload` options for reuse.

### 2.4 Interactive motion

- `GlassSection` tracks pointer enter/leave across all of its child widgets
  (event filter installed on children), easing a 2 px lift, an accent glow and
  one light sweep across the glass; disabled under reduced motion.
- `StatPill` eases a hover lift and accent glow on enter.
- `ModelDialog` now uses `GlassSection` cards for Provider, Local Ollama /
  Kilo and Model instead of native `QGroupBox` frames.

### 2.5 Page-switch rise

Switching Settings categories also cross-fades the incoming page (160 ms) via
`SettingsWorkspace._on_nav_changed`, gated by the same reduced-motion flag.

`motion.fade_in(widget, duration, rise=14)` now optionally eases the incoming
page's root layout up from 14 px of extra top margin in step with the opacity
fade. `MainWindow._fade_workspace_page` uses it for every full-page switch
(models, history, intelligence, settings), skipped under reduced motion.

### 2.6 Panel empty states

The dock panels that still showed bare empty tables got the shared faceted
glass emblem: **Checks** (diagnostics tree) and **Ports** (listening ports)
now overlay a `DepthEmptyState` centered on their viewport, **Tasks** uses a
compact 38 px emblem above its empty task and test lists, and **Automations**
shows the same compact emblem when the workflow list is empty.
`DepthEmptyState` accepts an `emblem_size` for compact lists. The older
`EmptyState` card primitive (Execution Timeline, Source Control, Preview,
History dialog) now renders a faceted `DepthEmblem` above its label too, so
every remaining placeholder carries the same 3D emblem.

### 2.7 Dialog headers

`PageHeader(compact=True)` gives the two modal dialogs the same identity at a
smaller scale: **Model Settings** (extruded chip emblem, gradient title) and
**Session History** (clock emblem), replacing their flat text-only
`dialogHeader` strips. The Session History table also overlays a compact
`DepthEmptyState` when there are no sessions to show.

### 2.8 Regression coverage

`tests/ui/test_premium_pages.py` locks in:

- the legacy `PageHeader` contract and animation toggle;
- `GlassSection` body hosting and painting;
- stat pill value changes repaint;
- history page delegates, stat counts, filter/empty-stage transitions;
- selection state painting in `SessionCardDelegate`;
- Models page sections being `GlassSection` cards.
