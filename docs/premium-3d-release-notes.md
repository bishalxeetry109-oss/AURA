# Premium 3D depth passes — release notes

_Summary of the 13-pass depth-series that upgraded the KALI shell from a flat
glass theme to a full six-layer 3D stage. Every pass is detailed in
`docs/frontend-cinematic-foreground-pass.md`; the interactive reference is
`docs/premium-3d-playbook.html`._

## The idea

A premium 3D IDE is a **lit room built around a flat workplane**. Depth lives
in the frame and the controls the user touches; code stays opaque, orthogonal
and still.

- **Six depth layers**: room (aurora, lattice, beams) → volume (glass panes,
  DOF) → slabs (docks, tabs, cards) → stage (editor plane, breathing rim) →
  touch (controls, orbs, buttons) → **foreground (bokeh, glints, shafts)**.
- **One light source**, parallax over tilt, silhouette over blur, ambient
  loops measured in seconds, interaction feedback under 480 ms, and every
  animation has a still frame for reduced motion.

## What shipped across the passes

| Pass | Feature | Key files |
| --- | --- | --- |
| 1 | Foreground atmosphere: 7 bokeh motes + 5 twinkling glints, click-through overlay on the ambient clock | `widgets/foreground_atmosphere.py` |
| 2 | Pointer-leaning light shafts, theme foreground packs, glass gradient scroll thumbs | `materials.py`, `qss/glass.py` |
| 3 | Scroll thumbs brighten for the focused scroll area (`depthFocus`) | `widgets/scroll_focus.py` |
| 4 | Agent-reactive glints (`working`), per-theme shaft angles, foreground theme cross-fade | `foreground_atmosphere.py`, `main_window_shell.py` |
| 5 | Dock-edge glint from the shared shaft sprite; theme-switch cross-fade | `living_chrome.py` |
| 6 | Capsule shimmer from `glint_rate`; typing/wheel `depthPulse` on scroll thumbs | `command_capsule.py`, `scroll_focus.py` |
| 7 | Auto-repeat guard for thumb pulses; Depth Level `energy` drives glint cadence | `scroll_focus.py`, `foreground_atmosphere.py` |
| 8 | Zen mode dims the foreground without muting the room | `foreground_atmosphere.py` |
| 9 | Status-bar data chips get the hover sheen `_StatusChipLabel` | `main_window_status.py` |
| 10 | Section-header hover sheen; dock glint scales with Depth Level | `primitives.py`, `living_chrome.py` |
| 11 | Shared `sheen_animation` cadence; focus-aware panel sheen gain | `primitives.py` |
| 12 | Editor-tab hover sheen; fresh docs captures | `editor_tabs.py`, `docs/screenshots/` |
| 13 | Tab cadence by theme glint rate; bottom-panel tab sheen | `editor_tabs.py`, `panel_tab_bar.py` |
| 14 | Editor-toolbar action-capsule hover sheen | `editor_toolbar.py` |
| 15 | Sheen duration paced by the Depth Level dial; theme-switch summary line + palette command | `primitives.py`, `main_window_theme.py` |

## Material and motion reference

| Theme | Foreground pack (`glint_rate`, `shaft_angle`) | Feel |
| --- | --- | --- |
| Cyber | 1.90 / 1.30 | bright, fast, steep shafts |
| Aurora | 1.05 / 1.05 | balanced shimmer |
| Dark / KALI | 1.00 / 1.00 | baseline |
| Obsidian | 0.80 / 0.95 | warm, restrained |
| Nord / Solar / Light | 0.75–0.85 / 0.85–0.90 | quiet, low-contrast |
| Cursor | 0.45 / 0.70 | calmest, flattest |

Depth Level scales intensity, parallax, glint cadence and dock-edge glints
(`subtle 0.55×`, `balanced 1.0×`, `cinematic 1.35×`). Reduced motion freezes
every layer on its still frame; Zen mode dims the foreground to 30 %.

## Verification

- `tests/ui/test_foreground_atmosphere.py` — 42 tests covering the foreground
  paint and overlay, theme packs, scroll focus/pulse helpers, tab, chip,
  header and toolbar sheens, and main-window wiring.
- Related suites pass throughout: aurora motion, living chrome, volumetric
  stage, depth follow-up/level, material packs, command capsule, theme and
  theme switch, status-bar chips, main window.
- `ruff check` clean on every touched file.
- Docs captures: `docs/screenshots/premium-foreground-atmosphere-dark.png`,
  `-aurora.png`; interactive playbook: `docs/premium-3d-playbook.html`.

## Where next

- Unify the hover sheen duration with the Depth Level dial.
- Add a one-line theme switch summary to the command palette.
- Capture a short screen recording of the foreground layer in motion.
