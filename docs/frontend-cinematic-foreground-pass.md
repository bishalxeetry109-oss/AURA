# Cinematic depth pass — foreground atmosphere and the 3D premium IDE

_Date: 2026-12-28 · Scope: `src/aura/ui/widgets/foreground_atmosphere.py` (new),
`src/aura/ui/main_window.py`, `src/aura/ui/widgets/main_window_theme.py`,
`tests/ui/test_foreground_atmosphere.py`, `docs/premium-3d-playbook.html`_

## 1. How an IDE gets a premium 3D look

A premium 3D IDE should feel like a **lit room built around a flat workplane**.
Code stays orthogonal, crisp and still; depth lives in the room, the chrome
and the controls the user touches.

The rules that carry the effect:

1. **One light source.** Everything is lit from above — a brighter top lip, a
   shaded underside, a shadow falling downward.
2. **Depth belongs to the frame, never the text.** The editor plane, terminal
   and prose stay flat and opaque. Ambient light, glass, shadows and motion
   surround the reading surface.
3. **3D is sold by relative motion, not decoration.** Layers at different
   depths must move by different amounts under the same camera (pointer)
   motion. If everything scales or fades equally it reads as a slideshow.
4. **Silhouette sells volume.** Extruded thickness, a lit rim and a soft glow
   read more 3D than any blur or drop shadow.
5. **Slow at rest, fast under the pointer.** Ambient loops span seconds;
   interaction feedback lands in 120–480 ms.
6. **Every animation has a still frame.** Reduced motion and Zen mode freeze a
   composition instead of deleting it.
7. **Opaque where you read, translucent where you rest.**
8. **Theme-authored materials.** Light themes own quieter, lighter packs — not
   dark alpha inverted.

## 2. The layer stack

| Layer | Role | KALI implementation | Motion |
| --- | --- | --- | --- |
| L0 — Room | Lit space behind the workbench | live aurora glows, light shafts, perspective floor lattice, bokeh motes, shooting star | slow ambient clock (15 fps) |
| L1 — Volume | Mid-ground architecture | floating extruded glass panes, depth-of-field, per-theme packs | pointer parallax, drift |
| L2 — Slabs | Workbench chrome | glass docks, rail tiles, extruded tabs, command capsule, chat slabs | hover lift, sheen |
| L3 — Stage | Reading planes | opaque editor plane, breathing focus rim, travelling highlight, lit active-line band | focus breath, orbit |
| L4 — Touch | Controls | quick-start tiles, send orb, CTA buttons, toasts | tilt, press sink, pulse |
| **L5 — Foreground** | **Nearest-camera atmosphere** | **defocused bokeh motes + twinkling glints over the chrome (new)** | **fastest parallax, slow drift** |

The new L5 plane completes the depth dialogue: until now everything lived
*behind* or *inside* the workbench, so the shell could still read as a flat
picture pasted on a nice background. A handful of large, out-of-focus motes and
tiny glints moving **in front of the chrome** — faster than any background
layer — makes the eye place the workbench inside a physical volume.

## 3. What shipped

### 3.1 `widgets/foreground_atmosphere.py`

- `paint_foreground_atmosphere(painter, rect, theme, seconds, tokens,
  parallax, intensity)` — pure painter, testable without a widget:
  - **7 bokeh motes** anchored near the frame edges (never across the centre of
    the reading zone), each with its own radius, depth factor, drift clock and
    aurora colour. The sprite is a cached soft radial disc (bright core, faint
    photographic ring, zero edge) blitted per frame.
  - **5 twinkling glints** — tiny white points with an aurora halo that
    breathe in and out at independent phases.
  - **Depth-proportional parallax**: near layers shift up to ~4% of the canvas
    for a full pointer sweep, far ones less, so the foreground visibly moves
    faster than the room behind it.
  - **Theme packs**: light themes use ~0.52× tone, and the intensity argument
    scales the whole layer (Depth Level, Zen mode, reduced motion).
  - Tiny rects (`< 120×90`) and zero intensity skip painting.
- `ForegroundAtmosphere(QWidget)` — a click-through, translucent overlay that
  spans its host. It owns no timer: `set_phase(phase, parallax, intensity)` is
  driven by the main window's existing ambient clock.
  - `set_tokens` / `set_theme` / `set_animated` / `set_enabled` mirror the rest
    of the depth stage.
  - Under reduced motion the overlay freezes at phase 0 with no parallax.

### 3.2 Main-window wiring

- `MainWindow.__init__` calls `_mount_foreground_atmosphere()` right after the
  menu is built; the overlay is raised once and matches the window rect on
  resize (`resizeEvent` → `follow_host`).
- `_tick_aurora` feeds the same phase, eased parallax and
  `ambient_intensity × depth_scale` that drive the background stage, so the two
  planes stay on one clock and one depth dial.
- `_apply_theme` pushes tokens, theme name, motion state and
  `ambient_background` visibility into the overlay.
- Because the layer is decoration only: `WA_TransparentForMouseEvents`, very
  low alpha, and it never intercepts input or covers dialogs (modal palettes
  are separate windows with their own depth scrim).

### 3.3 Playbook

`docs/premium-3d-playbook.html` now documents six depth layers and includes a
live CSS foreground bokeh layer (`--px/--py` parallax, glints, reduced-motion
freeze) so the design language can be reviewed outside the app.

## 4. Verification

- `tests/ui/test_foreground_atmosphere.py` (11 tests): paints over a black
  frame, animates across time, responds to pointer parallax, quiets with
  intensity, skips tiny / zero-intensity rects, renders for every palette, is
  dimmer on light themes, overlay stays click-through and follows host resize,
  freeze/toggle semantics, main-window mount + geometry sync, and theme-token
  propagation.
- Related regressions: `test_aurora_motion`, `test_living_chrome`,
  `test_volumetric_stage`, `test_depth_followup`, `test_depth_level`,
  `test_main_window` — all pass.
- `ruff check` clean on all touched files.

Screenshots (offscreen capture, 1440×900):

- `docs/screenshots/premium-foreground-atmosphere-dark.png`
- `docs/screenshots/premium-foreground-atmosphere-aurora.png`

## 5. Follow-up pass — shafts, material packs and scroll thumbs

All three next steps from the first pass shipped in the same session:

### 5.1 Foreground light shafts

`paint_foreground_atmosphere` now paints three long feathered **light shafts**
between the bokeh motes and the glints. Each shaft has its own rest angle,
thickness and drift clock; it **leans up to ±9° with the pointer** (plus a slow
±3.5° breathing sway) so the light source feels attached to the camera. The
shaft sprite is cached per accent colour and drawn through a rotate + squash
transform.

### 5.2 Theme-authored foreground material packs

`theme/materials.py` gained `foreground_for(theme)` with:

| key | effect |
| --- | --- |
| `mote_alpha` | multiplier on the bokeh strength |
| `glint_rate` | multiplier on glint twinkle + drift cadence |
| `shaft_alpha` | multiplier on the shafts |
| `parallax` | multiplier on foreground parallax travel |

Cyber is the liveliest pack (`glint_rate 1.9`, `shaft_alpha 1.35`), Cursor the
quietest (`0.45` / `0.65`) and Nord/Obsidian/Solar sit between. The painter
reads the pack for the resolved theme so the foreground follows the same
theme-authored material rule as the room and volumetric stage.

### 5.3 Depth-tinted scroll thumbs

`theme/qss/glass.py` now paints scrollbar handles as lit glass pills: a
horizontal (vertical bar) or vertical (horizontal bar) gradient, a soft border
with a **specular top edge**, and a brighter gradient on hover plus a solid
press fill. New glass tokens: `thumb_a`, `thumb_b`, `thumb_hi_a`, `thumb_hi_b`,
`thumb_border` (separate light and dark values).

### 5.4 Verification

- `tests/ui/test_foreground_atmosphere.py` now has 13 tests: the paint /
  animation / parallax / intensity / palette / light-theme checks, material
  pack coverage + theme ordering, shaft rendering and pointer lean,
  click-through + resize, freeze/toggle, main-window mount + theme sync.
- `test_material_packs`, `test_volumetric_stage`, `test_depth_followup`,
  `test_theme`, `test_theme_switch_sweep` pass alongside it.
- `ruff check` clean; the concurrent main-window refactor that moved
  `_workspace_index_cache` into `MainWindowWorkspaceMixin` dropped its
  `@property` decorator — restored, so the index status update no longer
  raises in the Qt event loop.

## 6. Follow-up pass 2 — focus-lit thumbs, agent-reactive dust, shaft angles

The three remaining ideas shipped as well:

### 6.1 Focus-lit scroll thumbs

Qt has no stylesheet selector for "this scroll bar belongs to the widget that
holds keyboard focus", so `widgets/scroll_focus.py` adds a small focus hook:

- `scroll_area_for(widget)` walks up to the enclosing `QAbstractScrollArea`.
- `sync_scroll_focus(active_bars, focused)` tags the focused area's vertical
  and horizontal bars with a `depthFocus` property (and untags the previous
  ones, repolishing both so QSS re-evaluates).
- `MainWindow._on_focus_changed` runs the sync on every application focus
  change.
- `glass_qss` now has `QScrollBar[depthFocus="true"]` rules: the handle takes
  the hover-bright gradient with an accent border and a specular top lip, and
  the `:hover` state before it raises the border to `accent_70`.

### 6.2 Agent-reactive foreground dust

`paint_foreground_atmosphere(..., working=True)` multiplies the glint cadence
by 1.6 and the glint halo/core by 1.25. `ForegroundAtmosphere.set_working`
toggles it. While the agent is streaming, `_tick_aurora` (now in
`main_window_shell.py`) keeps the ambient room held for performance but still
advances the foreground clock with `working=True`, so the dormant room stays
still while the near-camera glints wake up.

### 6.3 Per-theme shaft angle packs

`foreground_for(theme)` adds a fifth key, `shaft_angle`, which multiplies both
the rest angle and the pointer lean of the foreground shafts. Cyber runs
steeper (`1.30`), Cursor flatter (`0.70`), and the rest sit between.

### 6.4 Verification

- `tests/ui/test_foreground_atmosphere.py` now has 17 tests: working-state
  brightening, widget working toggle, `scroll_focus` tagging/clearing, and the
  main window focus hook lighting the explorer's scroll bars.
- `test_material_packs`, `test_theme_switch_sweep`, `test_aurora_motion`,
  `test_volumetric_stage` and the unit `test_theme` suite pass; ruff clean.

## 7. Follow-up pass 3 — theme fade and dock-edge glint

- **Theme-switch foreground fade.** `ForegroundAtmosphere.replay_theme_fade`
  runs a 320 ms out-of-cubic `QVariantAnimation` from 0 → 1 that multiplies the
  foreground intensity, so the old pack is gone the instant themes swap and
  the new bokeh sinks back in instead of cutting hard. `_apply_theme` starts it
  only when the resolved theme actually changed, and reduced motion lands on
  the still frame at full strength immediately.
- **Dock-edge glint.** `living_chrome.paint_dock_edge_glint` reuses
  `foreground_atmosphere.shaft_sprite` (now public) along the dock's inner edge
  during `DockRevealWash`: an elliptical bloom rotated 90° on left/right edges,
  flat on top/bottom edges. It shares the reveal's `fade` so it peaks mid-open
  and disappears with the wash, and fades out cleanly at `fade <= 0.01`.

Verification: `tests/ui/test_foreground_atmosphere.py` gained a theme-fade
replay test (including the reduced-motion landing), a dock-edge glint paint
test (left/top edges, zero fade skipped), and a main-window test asserting a
`set_theme` switch replays the fade; the living-chrome suite continues to
pass.

## 8. Follow-up pass 4 — pack cross-fade and panel-tab shimmer

- **True pack cross-fade.** `ForegroundAtmosphere.crossfade_from(prev_tokens,
  prev_theme)` keeps the previous pack and drives a 320 ms out-cubic blend;
  `paintEvent` paints the old pack weighted `1 - blend` and the new one
  weighted `blend` over the same deterministic positions, so the bokeh
  morphs between themes rather than cutting. `paint_foreground_atmosphere`
  gained a `strength` argument for that weighting. Reduced motion snaps the
  blend to 1. `_apply_theme` passes the previous tokens/theme from before the
  swap.
- **Panel-tab shimmer.** `paint_panel_tab` now draws the shared shaft sprite
  as a subtle accent bloom behind the hovered header tab (anchored at the
  accent pillar, clipped by tab hover level), so panel headers, dock edges
  and foreground light shafts all share one light grammar.

Verification: `tests/ui/test_foreground_atmosphere.py` is 22 tests including
the cross-fade mid-blend render and panel-tab bloom; theme-switch, living
chrome and material-pack suites pass; ruff clean.

## 9. Follow-up pass 5 — capsule shimmer and pack-tinted scroll thumbs

- **Command-capsule shimmer.** `CommandCapsule.paintEvent` now draws the shared
  shaft sprite as a bloom along the capsule, following the pointer-tracked
  `_glow_x` and scaled by hover, clipped inside the glass body. The top strip
  now shares the same sprite as the foreground shafts, dock glints and panel
  tabs.
- **Pack-tinted scroll thumbs.** `_glass_tokens` reads `foreground_for(theme)`:
  `mote_alpha` scales the resting thumb gradient and `glint_rate` scales the
  hover gradient (with caps so light themes stay readable). Cyber scroll
  handles land noticeably brighter than Cursor's while both keep the shared
  glass shape.

Verification: `tests/ui/test_foreground_atmosphere.py` (24 tests) covers the
capsule hover shimmer and the per-theme hover gradient difference; capsule,
depth-follow-up, living-chrome and theme suites pass; ruff clean.

## 10. Follow-up pass 6 — shimmer cadence and typing echo

- **Capsule shimmer cadence.** `CommandCapsule` remembers its theme and
  exposes `shimmer_strength()` — `0.75 + 0.25 × glint_rate`, clamped 0.45–1.5 —
  which scales the hover shimmer opacity. Cyber's capsule sheen is stronger
  than Cursor's, matching the foreground glints.
- **Typing echo on scroll thumbs.** `scroll_focus.pulse_scroll_thumbs` tags a
  scroll area's bars with `depthPulse` for ~420 ms and clears it via a
  single-shot timer; `ScrollPulseFilter` is installed once per application
  (from `MainWindow.showEvent`) and pulses the focused scroll area on any
  keypress. `glass_qss` lights `QScrollBar[depthPulse="true"]` with the hover
  gradient and an `accent_70` border, so typing in the editor or any scroll
  pane makes its handle glow briefly then settle.

Verification: `tests/ui/test_foreground_atmosphere.py` is now 26 tests
(keypress pulse and clear, capsule shimmer strength/render by theme);
command-capsule, depth-follow-up and unit theme suites pass; ruff clean.

## 11. Follow-up pass 7 — wheel pulse and theme cadence

- **Wheel navigation pulses the thumb too.** `ScrollPulseFilter` now handles
  `QEvent.Type.Wheel` in addition to `KeyPress`, resolving the scroll area from
  the event target's ancestors (the wheel often lands on a scroll area's
  viewport) and pulsing its handles for the same ~420 ms echo.
- **Dock-edge glint cadence follows the theme pack.** `DockRevealWash` accepts
  a `theme` and derives `glint_strength = specular × motion_scale` (clamped
  0.45–1.5) from `motion_material_for(theme)`, scaling the glint's opacity.
  All four reveal call sites in `main_window_docks.py` pass the current theme;
  Cyber's edge bloom is stronger than Cursor's.

Verification: `tests/ui/test_foreground_atmosphere.py` is 28 tests (wheel
pulse, dock glint strength by theme); living-chrome suite passes; ruff clean.

## 12. Follow-up pass 8 — energy dial and auto-repeat guard

- **Depth Level now drives the glint cadence as well as intensity.** The
  painter takes an `energy` multiplier (`0.55` subtle → `1.35` cinematic):
  glint rate scales `0.62 + 0.38 × energy` and the glint boost scales
  `0.82 + 0.18 × energy`. `ForegroundAtmosphere.set_depth_scale` stores it and
  both `_apply_theme` and `_set_depth_level` (main window) push the current
  scale, so switching depth from the menu or Settings immediately livens or
  quiets the foreground.
- **Held keys no longer re-pulse.** `ScrollPulseFilter` skips auto-repeat
  keypresses, so holding a key triggers one thumb echo instead of a constant
  strobe.

Verification: `tests/ui/test_foreground_atmosphere.py` is 32 tests including
energy frame comparison, depth-scale clamping, auto-repeat suppression and
the main-window depth-level wiring; ruff clean.

## 13. Follow-up pass 9 — Zen quiet and status-chip sheen

- **Zen mode quiets the foreground without muting the room.**
  `ForegroundAtmosphere.set_zen` applies a `_ZEN_DIM` scale (0.30) to the
  painted intensity; `_toggle_zen_mode` sets/clears it and `_apply_theme`
  restores it from `_zen_mode`, so the dim state survives theme changes while
  the background room stays lit at its normal Zen intensity.
- **Status-bar data chips get the hover sheen.** `_StatusChipLabel` replaces
  the plain QLabel chips (`project`, `index`, `model`, `usage`, `cost`,
  `budget`, `agent`): it sets `WA_Hover` and paints the same 240 ms diagonal
  sheen sweep as the status buttons under its text. The glass stylesheet also
  gained `:hover` rules for the chip labels (brighter glass gradient + accent
  border).

Verification: `tests/ui/test_foreground_atmosphere.py` is 36 tests (Zen dim
gating and reopen persistence, chip sheen paint, chip hover QSS); status-bar,
theme and foreground suites pass; ruff clean.

## 14. Follow-up pass 10 — panel-tab sheen and energy-aware dock glint

- **Section headers carry the hover sheen.** `SectionHeader` (EXPLORER, OPEN
  EDITORS, OUTLINE, and every panel header built on the primitive) now runs a
  260 ms diagonal sheen sweep across its rounded glass tab on pointer entry,
  layered over the existing hover level and shaft bloom. Reduced motion skips
  it (`motion_allowed()` gate). `sheen_level()` exposes the animation value
  for tests.
- **Dock-edge glint honours the Depth Level dial.** `DockRevealWash` accepts
  `depth_scale` and scales its edge glint by `0.55 + 0.45 × depth_scale` before
  the `specular × motion_scale` theme factor (clamped 0.35–1.6). All four
  reveal call sites pass `self._depth_scale()`, so Subtle is quieter and
  Cinematic brighter on dock open.

Verification: `tests/ui/test_foreground_atmosphere.py` is 38 tests (header
sheen paint, depth-scaled glint strength); lint clean on every touched file.

## 15. Follow-up pass 11 — shared sheen cadence and focus-aware panel sheen

- **One sheen helper for every hover light.** `primitives.sheen_animation`
  (260 ms, OutCubic) is the single source of the hover-sheen curve; the
  section headers and both status-chip classes (`_StatusSheenButton`,
  `_StatusChipLabel`) build their animations from it.
- **Panel sheen fades when its dock is unfocused.** `SectionHeader` computes
  `sheen_gain_for_panel()` on pointer entry: full gain when the focused widget
  lives in the same `QDockWidget`, 0.35 otherwise (and 1.0 when no dock or no
  focus is present). The painted sheen alpha multiplies by that gain, so the
  active dock's headers shimmer brightest while inactive panels stay quiet.

Verification: 38 foreground tests plus ruff clean on the touched files.

## 16. Follow-up pass 12 — tab-strip sheen and fresh capture

- **Editor tab hover sheen.** `_DepthTabBar` now runs the shared
  `sheen_animation` curve when the pointer enters a different tab and paints
  a diagonal sheen band clipped to that tab's rounded slab
  (`_paint_hover_sheen`). Leaving the bar or disabling motion stops and clears
  the sweep; `sheen_level()` exposes the animation value.
- **Fresh full-window capture.** `docs/screenshots/premium-foreground-atmosphere-dark.png`
  and `-aurora.png` were re-captured at 1440×900 after the foreground,
  cross-fade, scroll-thumb and sheen passes.

Verification: `tests/ui/test_foreground_atmosphere.py` is 39 tests (tab sheen
render comparison included); ruff clean.

## 17. Follow-up pass 13 — cadence by theme and bottom-panel tab sheen

- **Tab sheen cadence follows the theme.** `_DepthTabBar.set_theme_name` stores
  the theme (fed from `EditorTabs.set_theme`) and `_start_hover_sheen` sets the
  animation duration to `SHEEN_DURATION_MS / (0.6 + 0.4 × glint_rate)` (clamped
  120 ms+), so Cyber's hover sheen sweeps faster and Cursor's slower.
- **Bottom-panel tabs get the same sheen.** `PanelTabBar` gained the shared
  sheen animation with its own `set_theme_name`, hover start/leave reset and
  `_paint_hover_sheen` band, and `MainWindow._apply_theme` feeds the panel tab
  bar the resolved theme name. Terminal / Problems / Output / Debug tabs now
  share the same hover grammar as the editor tabs.

Verification: `tests/ui/test_foreground_atmosphere.py` is 41 tests (tab cadence
ordering by theme, panel tab bar sheen render); ruff clean.

## 18. Follow-up pass 14 — toolbar sheen and release summary

- **Editor-toolbar hover sheen.** `add_button` now creates a
  `_SheenToolButton` (a QToolButton driven by `sheen_animation`): hovering a
  toolbar action runs a diagonal sheen band clipped to its 7 px-rounded body,
  gated by the host window's `_motion_ok`, with `sheen_level()` for tests.
- **Consolidated release notes.** `docs/premium-3d-release-notes.md` sums up
  the 14 passes, the material/motion tables, verification and next steps in
  one reviewable page.

Verification: `tests/ui/test_foreground_atmosphere.py` is 42 tests (toolbar
sheen render included); ruff clean across every touched file.

## 19. Follow-up pass 15 — depth-paced sheen and theme summary

- **Sheen duration follows the Depth Level dial.** `primitives.sheen_duration_for(glint_rate)`
  computes `SHEEN_DURATION_MS / (0.6 + 0.4 × rate) / (0.55 + 0.45 × depth_scale)`
  (floored at 90 ms); `set_sheen_depth_scale` stores the dial. Every hover
  sheen (section headers, status chips, toolbar buttons, panel tabs, editor
  tabs) sets its animation duration from it on entry, and `_apply_theme` /
  `_set_depth_level` push the current scale.
- **Theme-switch summary.** `MainWindow._theme_summary(theme)` describes the
  resolved theme's material pack (`glint 1.90× · shafts 1.30× · depth Balanced`)
  and `set_theme` shows it as a status message; a new palette command
  **Preferences: Current Theme Summary** (`_show_theme_summary`) surfaces the
  same line on demand.

Verification: `tests/ui/test_foreground_atmosphere.py` is 44 tests (duration
ordering by depth and theme, theme summary status message); ruff clean.

## 20. Follow-up pass 16 — busy tempo and palette theme toast

- **Sheen tempo follows the agent.** `primitives.set_sheen_busy(on)` scales
  `sheen_duration_for` by 0.7× while the agent is generating; `_tick_aurora`
  toggles it on the busy branch and clears it when the run settles, so every
  hover light quickens with the work.
- **Palette theme picks raise a summary toast.** The `Preferences: Color Theme`
  commands now route through `_switch_theme_from_palette`, which applies the
  theme and calls `notify("Theme switched", self._theme_summary(theme), …)` so
  the material summary is visible beyond the status strip.

Verification: `tests/ui/test_foreground_atmosphere.py` is 46 tests (busy
duration factor, palette toast payload); ruff clean.

## 21. Follow-up pass 17 — cycle summary and playbook sync

- **Cycle Theme reports the summary too.** `_cycle_theme` now shows
  `_theme_summary(nxt)` in the status bar (falling back to `Theme: <name>` if
  the summary fails), so cycling themes gives the same material readout as
  palette switches.
- **Playbook updated.** `docs/premium-3d-playbook.html` now documents the
  depth/theme-scaled sheen formula and the agent-busy speed-up under its
  Motion budget section.

Verification: `tests/ui/test_foreground_atmosphere.py` is 47 tests (`_cycle_theme`
summary message); ruff clean.

## 22. Follow-up pass 18 — preview foreground and tempo readout

- **Settings depth preview shows the foreground.** `DepthPreview.paintEvent`
  paints `paint_foreground_atmosphere` over the ambient miniature (same
  parallax vector, `depth_scale` as energy/intensity), clipped to the rounded
  card. The painter's tiny-rect threshold was relaxed from 120×90 to 100×64 so
  the 260×86 preview still gets the layer.
- **Sheen tempo in the summary line.** `_theme_summary` appends
  `· sheen <ms> ms` computed via `sheen_duration_for(pack['glint_rate'])`, so
  the status message now reports the exact sweep tempo for the theme and
  depth level.

Verification: `tests/ui/test_foreground_atmosphere.py` is 49 tests (preview
paint call recording, summary tempo text); depth-level suite passes; ruff
clean.

## 23. Where the next gains are

| Opportunity | Impact | Why it fits |
| --- | --- | --- |
| Preview the cross-fade in the depth preview on theme change | Low | The miniature would match the shell's transition |
| Move the depth summary into a small tooltip on the depth combo | Low | Keeps the status bar quiet |
