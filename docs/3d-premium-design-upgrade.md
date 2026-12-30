# Premium 3D design upgrade — generated artwork + animated depth

_Scope: `src/aura/ui/widgets/art_assets.py` (new), `ambient_backdrop.py`, `welcome_hero.py`,
`brand_mark.py`, `splash.py`, `scripts/generate_art_assets.py` (new), generated plates under
`src/aura/ui/assets/images/`._

## Analysis — what makes an IDE read as 3D and premium

KALI already had a strong layered base: token-driven palettes and depth materials
(`theme/materials.py`), a painted ambient room (`ambient_backdrop.py`), a volumetric stage of
floating glass panes (`volumetric_stage.py`), sculpted chrome (`sidebar_3d.py`,
`premium_pages.py`, `living_chrome.py`), and a global reduced-motion contract (`motion.py`).
Four opportunities separated it from a genuinely premium 3D look:

1. **Material richness.** Painted gradients are crisp, but they lack the organic micro-detail —
   liquid light, caustics, bokeh — that reads instantly as rendered 3D art.
2. **Hero objects.** The welcome orb was pure gradients and the splash emblem was a flat
   extruded square. A single lit object with refraction and a soft shadow gives the shell a
   focal identity.
3. **Camera motion.** The baked canvas was static between resizes. A slow cinematic drift plus
   pointer parallax makes the room feel physical without competing with the content.
4. **Discipline.** 3D must stay atmospheric behind the workbench: the room plate stays under
   ~50% opacity, the theme vignette and aurora wash are re-applied on top, and editor surfaces
   remain opaque so code contrast never drops.

## Generated artwork

`python scripts/generate_art_assets.py` deterministically renders four assets with NumPy and
Pillow (domain-warped sine fields for the aurora liquid, radial blobs for bokeh, faceted masks
for the prism, spherical shading for the orb):

| Asset | Render | Used by |
| --- | --- | --- |
| `aurora-room-dark.jpg` (1600×900) | obsidian glass room, violet → cyan aurora ribbons, bokeh rings, floor lattice | ambient room on dark themes |
| `aurora-room-light.jpg` (1600×900) | pearl frosted room, pastel caustic ribbons, lit glass panes | ambient room on light / solar themes |
| `crystal-orb.png` (512×512 RGBA) | transparent glass sphere with an aurora plasma core, rim fresnel and caustic | welcome hero `AuroraOrb` |
| `crystal-prism.png` (512×512 RGBA) | faceted crystal gem with iridescent facets and glints | splash emblem, welcome hero decoration |

## Integration

- **Artwork registry** — `widgets/art_assets.py` loads and caches each asset, offers cover-fit
  and centred rotated blits, and falls back to a null pixmap so a trimmed install keeps the
  pure-painted look.
- **Ambient room plate** — `ambient_backdrop._paint_room_plate()` cover-scales the plate once per
  `(theme family, size, DPR)` with a 7% overscan, then drifts it slowly on a sine clock and
  follows the pointer on a shallow parallax. The theme's aurora wash and vignette are re-applied
  on top so every palette (dark, aurora, cyber, nord, obsidian, light, solar) stays cohesive.
  Reduced motion paints the plate still. Measured cost at 1500×920: ~2.3 ms/frame (aurora),
  ~3.7 ms/frame (light).
- **Crystal orb** — `welcome_hero.AuroraOrb` clips the generated sphere inside the orb and adds
  a gentle ±8° sway beneath the painted orbit rings, gloss and rim arc.
- **Floating crystal** — `welcome_hero._paint_crystal()` drifts the prism gem beside the hero
  card grid with pointer parallax and bob; skipped on narrow editors.
- **Splash emblem** — new `CrystalMark` (`brand_mark.py`) paints the prism inside a breathing
  aurora halo and tilted orbit ring; `SplashScreen` now uses it.

## Verification

- Screenshots: `docs/screenshots/premium-3d-art-shell-aurora.png`,
  `premium-3d-art-shell-light.png`, `premium-3d-art-splash-aurora.png`,
  `premium-3d-art-splash-light.png`.
- UI tests: `tests/ui/test_ambient_backdrop.py`, `test_aurora_motion.py`, `test_splash.py`,
  `test_luminous_depth.py`, `test_depth_followup.py`, `test_hero_title_motion.py`,
  `test_premium_pages.py`, `test_shell_motion_polish.py` pass offscreen.
- `python -m ruff check` on every touched module passes.


## Follow-up pass — page headers and cursor-lit cards

- **Page header plate** — `premium_pages.PageHeader` now clips the generated room artwork inside
  its glass slab, drifting on a slow clock and sliding with pointer parallax under the aurora
  wash, perspective floor and specular sweep. Settings, Local Models and History headers inherit
  the same cinematic band automatically.
- **Cursor-tracked card specular** — `premium_pages.GlassSection` gained a soft radial highlight
  that follows the pointer across the card face (turbo-charged by the existing hover lift and
  sweep), so every settings section feels like lit glass instead of a static panel.
- Screenshots: `docs/screenshots/premium-3d-art-settings-dark.png`,
  `premium-3d-art-settings-light.png`, `premium-3d-art-models-dark.png`.


## Per-theme generated rooms

The room plate is no longer a single dark/light pair. `scripts/generate_art_assets.py` now renders a
bespoke aurora plate for every showcase palette (`ROOM_PALETTES` in the generator):

| Theme | Plate | Character |
| --- | --- | --- |
| dark / cursor / aurora | `aurora-room-dark.jpg` | indigo-violet aurora room |
| light | `aurora-room-light.jpg` | pearl frosted room |
| cyber | `aurora-room-cyber.jpg` | cyan → magenta neon ribbons |
| nord | `aurora-room-nord.jpg` | arctic frost palette |
| obsidian | `aurora-room-obsidian.jpg` | gold → violet → cyan |
| kali | `aurora-room-kali.jpg` | teal-indigo product palette |
| solar | `aurora-room-solar.jpg` | warm peach-coral pearl room |

`art_assets.room_art_name()` resolves the active theme's plate and falls back to the dark/light
family when a theme has no dedicated render. Screenshots: `premium-3d-art-theme-cyber.png`,
`premium-3d-art-theme-solar.png`, `premium-3d-art-theme-obsidian.png`.


## Agent dock — crystal halo mark

`brand_mark.HoloMark` (the agent empty-state and menu-bar badge) now layers the generated
`crystal-prism.png` behind the extruded K cube at sizes ≥ 48 px, with a slow ±6° sway, so the
chat welcome shares the crystal identity of the splash and hero while keeping the `HoloMark`
API and test contract intact.

Screenshot: `docs/screenshots/premium-3d-art-chat-mark.png` (zoom) and
`premium-3d-art-chat-dock-aurora.png` (full dock).


## Dock empty panels — crystal facets

`depth_empty.DepthEmblem` (used by automations, checks, debug console and other dock empty
states) now clips the generated `crystal-prism.png` inside its extruded diamond, so empty panels
show real crystal refraction behind the line icon instead of a flat gradient.

Screenshot: `docs/screenshots/premium-3d-art-depth-empty.png`.


## Theme picker thumbnails

`theme_picker.ThemeSwatch` now renders each theme's generated room plate (clipped, cover-fitted)
inside its miniature UI preview, so the Settings → General theme picker shows a real 3D aurora
preview for Dark, Light, Cursor, Cyber, Aurora, KALI, Nord, Solar, Obsidian and a split Light/Dark
preview for System.

Screenshot: `docs/screenshots/premium-3d-art-theme-picker.png`.


## Command palette — drifting aurora glass

`command_palette._GlassSurface` now paints the active theme's generated room plate behind the
command list at low opacity, drifting slowly on a 20 fps clock beneath the open sweep, so the
Ctrl+K launcher reads as lit glass instead of a flat dialog. `theme.tokens.active_theme_name()`
was added so the palette and the page header resolve the exact theme plate (including cyber,
nord, obsidian, kali and solar) rather than only the dark/light family.

Screenshot: `docs/screenshots/premium-3d-art-command-palette.png`.


## Theme-tinted hero orb

`welcome_hero.AuroraOrb` now washes the generated crystal sphere with the active theme's aurora
gradient (SourceAtop, clipped to the sphere) so the orb picks up the palette's hue on solar,
cyber, nord and obsidian instead of staying fixed violet.

Screenshots: `docs/screenshots/premium-3d-art-orb-aurora.png`, `premium-3d-art-orb-solar.png`.


## Status bar — living aurora hairline

`living_chrome.StatusAuroraLine` sits on the top edge of the status bar: a theme-aurora gradient
hairline with a soft downward glow and a slow travelling spark. It follows the status bar's
resize, honours reduced motion (static hairline), and re-tints whenever the theme changes.

Screenshot: `docs/screenshots/premium-3d-art-status-bar.png`.


## Crystal app icon

`scripts/generate_art_assets.py` also renders `kali-icon.png` (256 px) and a multi-resolution `kali-icon.ico` (16 to 256 px): the faceted crystal prism
on a rounded aurora ground with a glass rim. `aura.app.app_icon()` and
`main_window_shell._apply_window_icon()` prefer it and fall back to `kali.svg`; the shell window
icon lookup was also corrected to the real `ui/assets` path.

Screenshot: `docs/screenshots/premium-3d-art-app-icon.png`.


## Regression pass

- `python -m pytest tests/unit -q` — full unit suite passes (1 skipped).
- `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q -n auto` — all ambient, artwork, shell,
  splash, theme, palette, premium-page and status-bar suites pass. The seven
  `test_stage05_chat_panel_response.py` / `test_stage06_4*_proposal_ui.py` failures from the
  chat refactor were fixed by guarding the optional `active.set_header(...)` call in
  `chat_panel._on_kilo_done` (28/28 pass after the fix).
- `python -m ruff check` passes on every touched module and `scripts/generate_art_assets.py`.

### Generated asset inventory

`src/aura/ui/assets/images/`: `aurora-room-{dark,light,cyber,nord,obsidian,kali,solar}.jpg`,
`crystal-orb.png`, `crystal-prism.png`, `kali-icon.png` — all reproducible with
`python scripts/generate_art_assets.py`.


## Agent dock header — aurora underline

`chat_3d.ChatHeaderBar` replaces the plain `chatHeaderBar` frame in the agent dock: same QSS
body, plus a theme-aurora hairline along the bottom edge, a soft upward glow and a slow travelling
spark. `ChatPanel.apply_theme` keeps its tokens and animation state in sync, and reduced motion
holds a static hairline.

Screenshot: `docs/screenshots/premium-3d-art-chat-header.png`.


## Living emblems and depth-scaled drift

- `depth_empty.DepthEmblem` now floats on a slow sine bob and sweeps a specular glint across the
  crystal facets, with `set_animated` forwarded through `DepthEmptyState` so reduced-motion
  leaves it still.
- `ambient_backdrop._paint_room_plate` scales its drift and pointer parallax by the active 3D
  depth intensity, so the Subtle setting is calmer and Cinematic moves more.


All seven theme families (aurora/dark, light, cyber, nord, obsidian, kali, solar) were captured
offscreen with no paint errors; nord and kali captures are saved alongside the others as
`premium-3d-art-theme-nord.png` and `premium-3d-art-theme-kali.png`.


## Second full UI pass

After the rotating crystal, theme picker, chat header, status aurora and empty-state fixes, the full
`tests/ui -q -n auto` suite ran again: only `test_main_window.py::test_kilo_auto_controls_are_opt_in`
failed under parallel load on a 2 s `KiloDiscoveryWorker.wait(2000)` timing check, and it passes
when re-run in isolation (3.8 s). No artwork or chrome suites regressed.


## Motion capture

`docs/screenshots/premium-3d-art-motion-aurora.webp` is an 18-frame, 960×610 animated WebP of
the live shell over ~7.5 s of simulated ambient phase (drift, aurora ribbons, sweep beam and
painted glass panes all move). Frame-to-frame pixel differences confirmed across the full frame.


## Packaging check

`python scripts/check_wheel.py` — PASS: the wheels contains 149 asset files including the new
`aura/ui/assets/images/` artwork and the README metadata.


## Artwork contract tests

`tests/ui/test_art_assets.py` locks the pipeline in: all ten generated files must exist on disk,
decode into pixmaps, every theme name in `palettes.THEMES` must map to a room plate (with
dark/light fallback for unknown names), and the centred-art blitter stays null-safe.


## Multi-resolution ICO

`kali-icon.ico` carries 16, 24, 32, 48, 64, 128 and 256 px frames for crisp Windows taskbar and
title-bar icons; `app_icon()` and `_apply_window_icon()` try it first, then the PNG, then the SVG.
`tests/ui/test_art_assets.py` now checks the ICO ships alongside the PNG and JPEG plates.


## Reduced-motion coverage

`AURA_REDUCED_MOTION=1` now also gates the command-palette plate drift
(`_GlassSurface.showEvent`) and the depth-emblem bob/glint (`DepthEmblem.__init__`), alongside
the existing `set_animated` hooks on the status aurora line and chat header bar.


## Sakura theme check

The Sakura theme's generated blossom room plate renders cleanly through the same pipeline
(theme swatch preview, welcome room and splash); capture saved as
`docs/screenshots/premium-3d-art-theme-sakura.png`.
