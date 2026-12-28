# KALI Design System — Luminous Depth

A developer quick reference for the premium 3D visual language. The long-form
analysis and pass-by-pass log live in
[frontend-volumetric-3d-pass.md](frontend-volumetric-3d-pass.md); the
interactive version is [premium-3d-playbook.html](premium-3d-playbook.html).

## The five layers

| Layer | What it is | Examples |
| --- | --- | --- |
| **L0 Room** | The slow aurora environment behind everything | `widgets/ambient_backdrop.py` (room plate, live aurora, depth lattice) |
| **L1 Volume** | Floating extruded glass panes inside the room | `widgets/volumetric_stage.py` (cached glow sprites) |
| **L2 Slabs** | Translucent chrome that holds content | rails, titles, tab bars, status bar, explorer, panels |
| **L3 Stage** | Raised cards, buttons and touch surfaces | `widgets/premium_pages.py` (AuroraEmblem, DepthButton), `widgets/starter_tile.py`, `widgets/send_orb.py` |
| **L4 Touch** | Light that reacts to the pointer | `paint_cursor_light`, pointer tilt, focus rims, hover lift |

The **code plane is not a layer**: the editor body stays opaque, orthogonal and
crisp. Depth belongs to the room, the chrome and the touch surfaces only.

## Rules

1. One light source, upper-left. Highlights are on top edges, shadows fall
   down-right.
2. Parallax, never tilt, for code. Text must stay pixel-stable.
3. Slow idle motion (≈15 fps ambient clock), fast pointer response
   (≈120–160 ms easing).
4. Every animation has a still frame and obeys `reduce_motion`
   (`motion_allowed(state)` / `set_animated(False)`).
5. Opaque editor, translucent chrome; never make code translucent.
6. Silhouette over blur: clear rims and speculars beat heavy background blur.
7. Theme-authored materials, not magic colours: read the palette/token dict.
8. Depth Level (`subtle` 0.55× / `balanced` 1.0× / `cinematic` 1.35×) scales
   the room's response, not the layout.

## Theme and token pipeline

```
palettes.py            THEMES + PALETTES + LIGHT_THEMES (Dark, Light, Cyber,
                       Cursor, Aurora, KALI Glass, Nord, Solar, Sakura, Obsidian)
  → tokens.py          resolve_theme, active_tokens, build_qss
  → qss/*.py           layered stylesheets (see order below)
  → materials.py       DEPTH_MATERIALS, MOTION_MATERIALS, VOLUMETRIC_MATERIALS
                       and volumetric_for(theme)
```

QSS layer order (later wins): `base` → `_clean_lightweight_qss` → `chat_qss`
→ `_status_button_qss` → `page_shell` → **`glass`** → `components` →
`sidebar` → `depth` → `main_section` → `compact` (when density=compact) →
`sidebar_suite` → `review_surface` → `panel_views` → `notifications` →
`auxiliary_surfaces` → `settings_pages` → `agent_cards` → **`chat_v2`**.

If you restyle a widget in a late layer, carry the specular top edge forward —
a flat `border:` there cancels the glass bevel (this happened to the composer,
section 34).

### Adding a theme

1. Add the palette to `src/aura/ui/theme/palettes.py` and to `THEMES`.
2. Add the theme to `LIGHT_THEMES` if its canvas is light.
3. Add depth/motion/volumetric material entries in
   `src/aura/ui/theme/materials.py`.
4. Confirm `glass_tokens(theme, palette)` resolves (look for empty values).
5. Add a UI test asserting the theme's signature accent and contrast, following
   `tests/ui/test_obsidian_theme.py`.

## Motion inventory

| Animation | Owner | Gate |
| --- | --- | --- |
| Aurora room, panes, parallax | `ambient_backdrop.py`, `volumetric_stage.py` | ambient clock + `motion_allowed` |
| Active editor rim breath / conic sweep | `editor_tabs.py` (`_DepthRim`) | `set_motion_enabled` |
| Starter tile pointer tilt | `starter_tile.py` | `set_animated` |
| Primary CTA attention pulse | `premium_pages.py` (`DepthButton.set_pulse`) | `set_animated` |
| Gradient title shimmer | `premium_pages.py` (`GradientTextLabel.set_animated`) | `set_animated` + show/hide |
| Boot splash + launch cross-fade | `widgets/splash.py`, `app.py` `reveal_shell` | `motion_allowed` |
| Theme-switch aurora wash, modal depth scrim | `ambient_backdrop.py`, `depth_scrim.py` | fade durations collapse to instant |

Timers start on `showEvent` and stop on `hideEvent`, so hidden widgets cost
nothing and tests can assert an idle frame.

## Performance habits

- Cache radial glows as sprites (`_glow_sprite`, `_GLOW_CACHE`,
  `_pane_glow`) — never build a `QRadialGradient` per frame per pane.
- Cache room plates per size/theme/DPR.
- Keep ambient work on a ~66 ms clock; pointer response is event-driven.
- Benchmark offscreen before/after paint changes
  (see section 25 of the pass log for the method and numbers).

## Verification

```bash
python -m ruff check .                      # touched files at minimum
python -m pytest tests/unit -q
QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q -n 4
```

Depth-specific coverage lives in `tests/ui/test_volumetric_stage.py`,
`test_depth_followup.py`, `test_depth_level.py`, `test_splash.py`,
`test_theme_switch_sweep.py`, `test_obsidian_theme.py`,
`test_sakura_theme.py`, `test_theme_registry.py`,
`test_luminous_depth.py`, `test_minimap_polish.py` and
`test_spatial_interactions.py`.
