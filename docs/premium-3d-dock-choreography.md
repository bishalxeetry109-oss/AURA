# Premium 3D dock choreography — slide + scale exit

_Date: 2026-12-28 · Scope: `src/aura/ui/widgets/dock_motion.py` (new),
`src/aura/ui/widgets/main_window_docks.py`, `tests/ui/test_dock_motion.py`_

## 1. Why dock motion matters for a premium 3D feel

Docks are the frame around the workplane. An IDE already gives them depth at
rest: glass faces, a specular top lip, layered shadow, and a width tween plus
edge wash when they open. The remaining break in the spatial story was that
**closing a dock still snapped the pane out of existence**.

In the layer model (L0 room → L1 volume → L2 workplanes → L3 controls →
L4 overlays), a closing dock should read as a physical pane receding from the
workplane — its inner edge wakes with accent light, it scales down toward its
own screen edge and fades into the room. Two constraints keep this premium
and safe:

1. **Visibility and layout stay immediate.** The dock still hides on the same
   tick so keyboard shortcuts, focus, layout reflow and every existing test
   keep the same contract. The exit motion is a purely presentational,
   click-through snapshot layered above the workplane — never a delay in
   hiding real widgets.
2. **Text stays static once settled.** Only the departing snapshot moves;
   nothing inside the editor or the dock's live content scales or tilts.

## 2. What shipped

### 2.1 `DockExitGhost` (`widgets/dock_motion.py`)

A short-lived `QWidget` overlay that:

- captures `dock.grab()` and sits at the dock's former geometry in window
  coordinates;
- is click-through (`WA_TransparentForMouseEvents`) and translucent, so the
  workplane stays usable while the ghost fades;
- animates 0 → 1 over 190 ms with an ease-in curve, applying:
  - **slide** 16 px toward the screen-edge side (left/right/top/bottom),
  - **scale** 1.0 → 0.95 about the screen-edge anchor,
  - **fade** opacity 1.0 → 0.2,
  - one **accent light band** along the edge facing the workplane;
- removes itself on finish.

The side is derived from the existing `_dock_reveal_edge` mapping: a right-
side panel recedes right, the bottom panel recedes down, and the Explorer
recedes left.

### 2.2 Wiring (`main_window_docks.py`)

`_choreograph_dock_exit(dock)` grabs the dock, spawns the ghost and tracks it
for tests; it no-ops when motion is off, when the window is not visible, or
when the geometry is too small. It is called before every user-driven dock
hide:

- `_toggle_dock_panel` (bottom panel)
- `_toggle_explorer_dock`
- `_toggle_chat_dock`
- `_show_explorer_dock(False)`
- `_show_chat_dock(False)`

Open behavior is unchanged: width tween (slide) + `DockRevealWash` (light
event), so open and close now share one choreography language.

## 3. Verification

`tests/ui/test_dock_motion.py` (4 tests):

- ghost paints different frames at 0 vs 0.5 vs 1.0 progress and reports
  active state/cleanup;
- ghost is click-through and falls back on unknown sides;
- closing the Explorer spawns a left-side ghost while the dock hides
  immediately; closing the chat dock spawns a right-side ghost;
- reduced motion (`_motion_ok = False`) skips the ghost entirely.

Related suites (`test_sidebar_upgrade`, `test_shell_motion_polish`,
`test_living_chrome`) and `ruff check` remain green.

## 3b. Follow-up shipped: content settle on dock open

`DockEnterSettle` mirrors the exit ghost on the way in. Once the reveal tween
completes (or immediately for the chat dock), a snapshot of the newly opened
pane is drawn from the workplane-facing edge with a small scale
(`1.022 → 1.0`) and offset (`10 → 0 px`) over 180 ms, plus a fading accent
band along the inner edge. The snapshot is opaque and click-through, so the
real content is simply static beneath it and takes over the moment the settle
ends — no text animation.

Wired through `_finish_dock_reveal`, `_finish_panel_reveal` and the two chat
dock open paths; skipped under reduced motion.

Tests: `tests/ui/test_dock_motion.py` (enter settle paints distinct frames and
a reopened Explorer dock spawns a left-side settle; reduced motion skips it).

## 3c. Follow-up shipped: maximize and layout-preset transitions

- **Layout presets** already route side-dock hides through
  `_show_explorer_dock(False)` / `_show_chat_dock(False)` and panel hides
  through `_toggle_dock_panel`, so they inherit the exit ghost and panel
  reveal unchanged.
- **Panel maximize** (`MainWindow._toggle_panel_maximize`) now ghosts both
  side docks before hiding them, and `_restore_docks_after_panel` plays the
  enter settle on every dock it brings back.

Tests: `test_dock_motion.py` adds a maximize → restore case asserting left
and right ghosts on hide and a settle on restore.

## 4. Next 3D gains

| Opportunity | Impact | Effort | Why it fits |
| --- | --- | --- | --- |
| Extruded preview tab | Low | S | Completes the tab strip as a slab row |
| Pointer light on dialog headers | Low | S | Shares the single chrome light with the main shell |
| Animated shelf reorder on pin | Low | S | Replays `pulse()` and lifts the pinned row out of the order |
| Content settle on dock open | Shipped — section 3b | Mirror the exit ghost during the width tween while keeping the live text static |
