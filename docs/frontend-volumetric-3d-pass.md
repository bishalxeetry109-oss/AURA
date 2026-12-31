# Volumetric 3D pass — analysis and upgrade

_Date: 2026-12-27 · Scope: `src/aura/ui/widgets/volumetric_stage.py`, `widgets/ambient_backdrop.py`, `tests/ui/test_volumetric_stage.py`_

## 1. How an IDE becomes premium 3D

A 3D IDE should feel like a lit studio the workbench sits inside, not a game
with code in it. The rule that keeps it premium: **depth belongs to the
environment and to controls that invite touch; code stays flat, orthogonal and
crisp.**

The depth hierarchy the shell already implements:

| Layer | Role | Treatment |
| --- | --- | --- |
| L0 — Room | Backdrop behind everything | aurora glows, light shafts, perspective floor lattice, drifting motes, shooting stars |
| L1 — Volume | Mid-ground architecture | **floating extruded glass panes with real parallax** (this pass) |
| L2 — Slabs | Workbench chrome | rounded glass docks with gradient fill, top specular lip, lift on hover |
| L3 — Stage | Active editor plane | opaque, rounded rim, hairline specular, glowing active tab |
| L4 — Touch | Controls | tiles, cards, rail icons: lift, glare, sheen, focus ring |

Rules that make that read as 3D rather than as decoration:

1. **One light source.** Everything is lit from the upper-left; shadows fall
   down-right, specular lips sit on top edges, glows follow the aurora colours.
2. **Depth is parallaxed, not tilted.** The camera moves a few pixels with the
   pointer; the workbench itself never leans. Text stays sharp and still.
3. **Motion is slow at rest, quick under the pointer.** Ambient loops run at
   10–20 fps over 7–15 s periods; interaction responses run 150–480 ms.
4. **Every animation has a still frame.** Reduced motion and zen mode drop the
   live layer to a quiet frame or a lower `intensity`; nothing disappears.
5. **Opaque where you read, translucent where you rest.** The editor stays
   opaque; docks, hero and panels let the room show through.
6. **3D objects need a silhouette.** Extruded thickness, a lit rim and a ground
   or air glow sell volume better than any blur or drop shadow.
7. **Theme-authored materials.** Each theme owns a depth material (lattice
   density, shadow weight, specular strength) so a light theme is not a dark
   theme with inverted alpha.

## 2. What was still flat before this pass

The ambient canvas had lights, a floor lattice and bokeh, but nothing between
the horizon and the chrome — the room read as a printed gradient. At the same
time every surface was already carrying glass and depth, so the missing piece
was a **mid-ground volume** that moves with the camera and gives the panes
something to float above.

## 3. What shipped

### 3.1 Volumetric stage (`widgets/volumetric_stage.py`)

- Seven `GlassPane` definitions anchored near the frame edges (so they never
  compete with content), each with its own anchor, depth, size, rest yaw/pitch,
  spin rate and accent.
- A small perspective projector rotates each pane around Y and X and applies a
  soft perspective divide.
- Per pane: soft radial glow, **extruded side faces**, a top-lit translucent
  gradient face, a travelling specular band clipped to the face, a lit top lip
  and a quiet full rim.
- Panes drift, turn and bob on independent clocks; **pointer parallax** shifts
  them in proportion to depth. `intensity` scales the whole layer for zen mode
  and is zero-safe; the whole pass is pure painting with no widget or timer.

### 3.2 Ambient composite (`widgets/ambient_backdrop.py`)

`_paint_live_aurora` now paints the volumetric stage after the depth lattice
and before beams and ribbons, so the light curtains wash over the panes and the
existing phase / parallax / intensity contract drives them for free. Static
frames (no `phase`) stay byte-identical, so reduce-motion and screenshots keep
their cached look.

## 4. Verification

- `tests/ui/test_volumetric_stage.py`: panes animate across phase, respond to
  parallax, quiet down with intensity, render for every theme material, skip
  tiny/disabled rects, and remain composited into the live ambient frame.
- Existing luminous-depth and aurora-motion suites continue to pass.
- `ruff check` clean on the new module and its test.

## 5. Next steps for an even deeper look

- Apply the same extruded-pane treatment to the active editor group as a
  low-alpha frame that pulses on focus change.
- Add pointer-reactive tilt (≤ 4°) to the agent quick-start tiles only, keeping
  the code plane flat.
- Per-theme pane counts/opacity in `materials.py` so light themes keep their
  quietness.

## 6. Follow-up pass (2026-12-28)

All three next steps are now shipped:

- **Breathing focus rim on the active editor group** —
  `EditorTabs.set_active_focus()` drives `_DepthRim.set_active_breath()`.
  `MainWindow._mark_active_editor_group` and `_on_focus_changed` keep the
  active group in sync as focus moves between split groups, and the rim eases
  between 0.18 and 0.31 alpha on a ~3.5 s breath. It stops under reduced
  motion, defers to Zen mode's steady 0.46 rim, and still replays the 1.0
  handoff pulse.
- **Pointer-reactive 3D tilt on agent quick-start tiles** — `StarterTile`
  applies a subtle QTransform perspective (≈ 4% corner shift) toward the
  pointer on hover, so the card tilts like a physical slab under the cursor.
  Resets on leave and is disabled with motion off.
- **Per-theme volumetric packs** — `materials.volumetric_for(theme)` sets
  `pane_alpha`, `pane_speed` and `pane_count` per theme: light/solar/nord stay
  quieter and slower, cyber is the liveliest, cursor uses fewer panes. The
  volumetric stage reads these instead of hard-coding one look.

Tests: `tests/ui/test_depth_followup.py` covers the theme packs, rim
breathing/hide, motion gating of the focus breath and tile tilt rendering.

## 7. Empty-state finish (2026-12-28)

A live capture of the Aurora shell showed the remaining flat spots were the
two empty states:

- **Explorer empty state** — the static folder tile is now an animated
  `AuroraEmblem` (extruded glass badge with orbit ring and glint), and the
  "No project open" title uses `GradientTextLabel`. Theme tokens and motion
  are fed from `ProjectExplorer.apply_theme` / `set_motion_enabled` (wired in
  `MainWindow._apply_theme`).
- **Agent empty heading** — "What can I help you build?" is now gradient
  display type. `GradientTextLabel` gained real word-wrap support (greedy
  line breaking, `heightForWidth`, per-line gradient fill and glow), so a
  narrow agent dock wraps to two balanced lines instead of eliding.
- Capture: `docs/screenshots/depth-audit-shell-aurora.png`.

## 8. Animated 3D CTAs (2026-12-28)

`premium_pages.DepthButton` replaces the flat QSS pills on the main calls to
action — the explorer's **Open Project / New Project** and the session history
page's **New Session / Start a new session**. A `QPushButton` subclass that
paints its own material: layered ground shadow that deepens on lift, an accent
gradient (primary) or frosted slab (secondary), cursor-triggered sheen sweep
and radial glow, lit top lip, hover rim, press sink and a focus ring. Tokens
and reduced-motion state flow from `ProjectExplorer.apply_theme` /
`set_motion_enabled` and `SessionHistoryPage.apply_tokens`.

## 9. 3D boot splash (2026-12-28)

`widgets/splash.py` adds a frameless, rounded **launch card** shown while the
workbench builds: the live ambient room behind the extruded `HoloMark`,
gradient **KALI IDE** wordmark, subtitle and a travelling loading beam. It
runs at ~30 fps, paints a single static frame when reduced motion is on, and
fades out (220 ms) as `MainWindow` appears. `app.py` shows it before building
the shell, lets it animate for ~420 ms, then reveals the window and dismisses
the splash. Tokens follow the configured theme.

Screenshots: `docs/screenshots/splash-screen-aurora.png`,
`docs/screenshots/splash-screen-light.png`. Tests: `tests/ui/test_splash.py`.

## 10. Chrome finish (2026-12-28)

- **Glass status bar** — the bottom strip is no longer a solid fill: the
  Aurora Glass layer now gives `QStatusBar` a translucent vertical gradient
  (so the ambient room reads through) with a specular top hairline.
- **Travelling focus light** — the active editor group's breathing rim adds a
  conical-gradient highlight that slowly circles the perimeter (≈ 7 s/lap),
  making the focused plane feel alive without touching the code surface.
- Live capture: `docs/screenshots/depth-audit-editor-aurora.png`.

## 11. Interactive playbook (2026-12-28)

`docs/premium-3d-playbook.html` is a self-contained page that demonstrates the
same design language live: a CSS 3D room with parallax glass panes and a
perspective floor, pointer-tilting glass cards, a breathing conic focus rim,
gradient display type, sheen CTA buttons, the five-layer depth table, the
motion budget and the eight rules of premium 3D. It mirrors the app's tokens
and respects `prefers-reduced-motion`.

## 12. Depth Level control (2026-12-28)

The room now has a user-facing intensity dial. `AppConfig.depth_level`
(`subtle` · `balanced` · `cinematic`, default `balanced`) scales the live 3D
stage: parallax strength and glow/volumetric intensity. It is available from
**View → Appearance → Depth Level** as an exclusive menu group and from the
command palette (`Preferences: Depth Level — …`), persists with the rest of
the config and is merged in `_save_settings`. `0.55×` for subtle, `1.0×` for
balanced, `1.35×` for cinematic.

The same choice is also a **"3D depth"** row in **Settings → General → Look**,
loaded and saved with the rest of the settings, and the Appearance menu check
state follows changes saved from Settings.

The scale is consistent across the whole app: the welcome hero's ambient stage
(`EditorTabs.set_depth_scale` → `WelcomeHero.set_depth_scale`) and the launch
splash (`SplashScreen(depth_scale=…)`) read the same value, not just the main
window's painted canvas.

## 13. Minimap glass finish (2026-12-28)

The editor minimap now matches the surrounding glass: a soft vertical wash
instead of a flat fill, top/bottom dissolve fades, an inset shade along its
left seam, a layered viewport thumb (accent gradient, lit top lip, outer glow
on hover/drag) and rounded problem markers with a soft halo for errors and
warnings.

## 14. Obsidian theme (2026-12-28)

A new built-in premium theme: **Obsidian** — onyx black glass, warm ivory
type, a champagne-gold accent (`#e5b567`) and a gold → violet → cyan aurora
ribbon. Shipped with its own:

- palette and Pygments syntax colours (`theme/palettes.py`),
- ambient stage spec (`theme/chat_qss.py`): gold/violet/cyan glows, three light
  beams, warm grid and a strong vignette,
- depth material (8×13 lattice, gold lines, higher specular), motion pack and
  volumetric pack (`theme/materials.py`),
- registration in the theme menu, rail theme cycle, command palette, theme
  picker swatches, settings combo and `resolve_theme`.

Preview: `docs/screenshots/splash-screen-obsidian.png`. Tests:
`tests/ui/test_obsidian_theme.py` (registration, QSS balance, WCAG AA).

## 15. Lit active-line glass band (2026-12-28)

The editor's current-line highlight is now a subtle lit glass band: the base
current-line fill is washed with an accent gradient fading left-to-right, a
white specular hairline along the top edge and a 2 px accent rail at the
viewport's left seam. A soft accent beam also glows behind the caret so the
insertion point reads as a lit object. Text contrast is unaffected since the
wash sits at ≤ 9% alpha and disappears toward the right.

## 16. Send orb (2026-12-28)

The agent composer's send button is now a painted glass orb
(`widgets/send_orb.py`): radial accent sphere with top gloss and inner shade,
a breathing halo while armed, hover lift, press sink, focus ring, a contrast-
aware tinted glyph and a muted glass state when disabled. It follows theme
tokens and reduced motion via `ChatPanel.apply_theme`.

## 17. Settings depth preview (2026-12-28)

`widgets/depth_preview.py` adds a live rounded miniature of the ambient 3D
room to **Settings → General → Look**. The **Depth preview** card renders the
current theme and Depth Level (intensity, volumetric panes, parallax) at
~15 fps and captions the active level (`Balanced · 1.00×`). It tracks the
theme picker, the 3D depth combo and the Reduce motion toggle; under reduced
motion it shows one static frame. Clicking the preview card cycles the level
(`Subtle → Balanced → Cinematic`). Capture:
`docs/screenshots/settings-depth-preview-obsidian.png`.

## 18. Cursor spotlight (2026-12-28)

The ambient room now has a soft aurora **light that follows the pointer**
(`paint_cursor_light`), painted behind the glass chrome and scaled by the
Depth Level and zen intensity. The main window already tracks the cursor for
parallax, so the spotlight rides the same 15 fps clock with no extra timer.
It skips positions outside the window and dims automatically on light themes.

## 19. Regression verification (2026-12-28)

- **Unit suite:** `python -m pytest tests/unit` — all passed (1 skipped).
- **Curated UI regression run (92 tests):** volumetric stage, depth follow-up,
  depth level, splash, Obsidian theme, theme contrast across all palettes,
  premium pages, settings pages, session history, chat panel smoke, minimap
  polish and spatial interactions — all passed.
- **Lint:** `ruff check` clean on every file touched across this document.
- One transient failure surfaced mid-run because `main_window_docks.py` was
  being edited concurrently; the immediate re-run and the full curated suite
  passed cleanly.

## 20. Light-theme audit fix (2026-12-28)

A live light-theme capture uncovered a theme-switch bug: the agent empty-state
heading (`GradientTextLabel`) was constructed with dark tokens and never
re-tinted, leaving pale text on the light canvas. `ChatPanel.apply_theme` now
updates `self.empty_hero` tokens alongside the starter tiles and send orb.
Capture: `docs/screenshots/depth-audit-shell-light.png`.

## 21. Theme-switch sweep (2026-12-28)

Added `tests/ui/test_theme_switch_sweep.py`: it cycles the live `MainWindow`
through every built-in theme (including System), asserts the resolved theme
name and that the window renders, then checks the agent empty heading is
re-tinted after switching to Light. A grep audit confirmed the other
`GradientTextLabel` / `AuroraEmblem` call sites already re-tint via
`apply_tokens`/`set_tokens` or read `active_tokens()` live.

## 22. Living window frame (2026-12-28)

`paint_ambient_rim` now adds soft aurora corner blooms at the top edge and,
when the ambient phase is supplied, a slow highlight that travels along the
top rim (≈ 9 s per crossing). `MainWindow.paintEvent` passes the existing
ambient phase, so the frame breathes with the room without another timer.

## 23. Theme-switch aurora wash (2026-12-28)

`_pulse_theme_change` now also launches a 380 ms diagonal aurora band that
sweeps across the room (`paint_theme_wash`) as the window eases back to full
opacity. It fires on theme, accent and zen transitions, honours reduced
motion (the pulse returns early), and reads the new palette's aurora colours.

## 24. Theme audit — Solar & Nord (2026-12-28)

Live captures of the two remaining light/cool palettes confirm the new
components theme correctly: Solar shows the warm amber gradient heading and
send orb on parchment glass; Nord shows the frost accent on arctic slate with
a correctly tinted heading. Captures:
`docs/screenshots/depth-audit-shell-solar.png`,
`docs/screenshots/depth-audit-shell-nord.png`.

## 25. Volumetric performance pass (2026-12-28)

Each pane glow was a fresh `QRadialGradient` ellipse per frame; it is now a
cached glow sprite blitted with opacity (one sprite per accent colour).
Offscreen benchmark at 1500×940, Aurora theme:

| Measurement | Before | After |
| --- | --- | --- |
| Volumetric stage alone | 7.93 ms/frame | 4.84 ms/frame |
| Full ambient frame with stage | 19.12 ms/frame | 13.55 ms/frame |

Roughly a 30% cut in ambient paint cost with the same visual result, leaving
more headroom under the 66 ms (15 fps) ambient clock.

## 26. Cycle Depth command (2026-12-28)

`Preferences: Cycle 3D Depth Level` joins the command palette; it advances
`Subtle → Balanced → Cinematic → Subtle` through `_cycle_depth_level`, so the
depth control can be driven without opening the menu or Settings.

## 27. Depth-of-field veil (2026-12-28)

`widgets/depth_scrim.py` veils the workbench behind floating palette dialogs
with a radial falloff — darker toward the edges, lighter where the palette
hovers — so the surface reads as closer to the viewer. `MainWindow` wraps the
command palette and quick open with `_open_modal_with_scrim` (170 ms fade in,
140 ms out, instant under reduced motion); the scrim is click-through and
never blocks the modal.

## 28. Light-theme welcome audit (2026-12-28)

Live capture of the light-theme welcome state (after the fade-in settles)
confirms the orb, volumetric panes, gradient title, glass action cards and
DepthButton CTAs all render with proper contrast on the light canvas.
Capture: `docs/screenshots/depth-audit-welcome-light.png`.

## 29. Primary CTA attention pulse (2026-12-28)

The explorer's empty-state "Open Project…" button is now the one element in
the room that asks to be pressed: `DepthButton.set_pulse(True)` draws a slow
breathing ring of `accent_soft` just outside the body (66 ms tick, 1.9 rad/s,
alpha 0.16–0.36, width 1.8–3.2 px), underneath the glass body so the gradient,
sheen and lift still read on top. The pulse honours the motion gate — it stops
on `set_animated(False)`, when hidden, and when disabled — and the button stays
a still frame at phase 0.

`test_depth_button_primary_pulse_animates` covers the timer start, the frame
difference between two phases and the stop under reduced motion. Tests:
`test_depth_followup.py` + `test_depth_level.py` green; ruff clean.

## 30. Launch cross-fade from splash to shell (2026-12-28)

The 420 ms splash hand-off was a hard cut. `reveal_shell(window, splash,
animated)` in `app.py` now starts the shell at `windowOpacity 0` and eases it
to 1 over 240 ms (`OutCubic`) while the splash simultaneously fades out over
220 ms — the launch card dissolves into the workbench instead of blinking away.
Under reduced motion the splash closes instantly and the shell shows at full
opacity with no animation. `test_reveal_shell_crossfades_main_window` verifies
the fade reaches full opacity and that the non-animated path is a still frame.

## 31. Specular shimmer across gradient titles (2026-12-28)

`GradientTextLabel` gained an opt-in `set_animated(True)`: a white (dark
themes) or pale-accent (light themes) stop drifts along the headline gradient
at 80 ms ticks (`0.5 ± 0.34` stop position), so the welcome hero and the
explorer's "No project open" title catch light as the aurora room breathes.
It is wired to `motion_allowed` for the chat hero and to
`set_motion_enabled` for the explorer, starts/stops on show/hide events, and
resets to a still frame at phase 0 when disabled. Covered by
`test_gradient_title_shimmer_animates`.

## 32. Glass scrollbars, including the chat well (2026-12-28)

The general scrollbar handles already carried the glass pill treatment; the
chat conversation well's own override (`QScrollArea#kali-well-3d`, appended
last so it won) was still a flat fill. Both now share one language: a
horizontal cylinder gradient across the thumb, a specular top edge, a
translucent border, and hover feedback that brightens the gradient, swaps the
border to `accent_45` and presses to `accent_soft`. The chat well gains 2 px
of breathing room (`width: 10px`, 1 px inner margin, 32 px minimum length).

`test_scrollbars_share_the_glass_language` builds the QSS for Dark, Light and
Obsidian and asserts the gradient + accent hover rules survive for both the
global scrollbar and the chat well.

## 33. Full regression sweep (2026-12-28)

A single-worker `pytest tests/ui` run was killed by the environment at ~31%;
the same suite with `-n 4` completed green at 100% (3 skips, one pre-existing
`QMouseEvent` deprecation warning in `test_panel_tabs.py`). `pytest tests/unit`
also completed green (4 skips). This closes the verification loop for sections
1–32 — no depth feature regressed any existing workbench test.

## 34. Composer specular edge restored (2026-12-28)

The chat v2 layer (appended last) was re-declaring `QFrame#chatComposer` with
a flat border, which dropped the specular top edge the glass layer had added,
so the composer read flatter than every other slab in the dock. The v2 rules
now carry the lit upper edge again (`composer_specular`, 0.95 alpha in light /
0.20 in dark) and the focused state replaces it with `accent_soft` beneath the
existing `accent_55` ring. Verified against the rendered Dark QSS.

## 35. Theme swatches lift toward the pointer (2026-12-28)

The theme tiles in Settings → Look were the last flat controls in the picker:
hover only brightened a hairline border. `ThemeSwatch.paintEvent` now lifts
the whole tile 1.6 px toward the cursor as hover eases in and adds an
`accent` halo ring (`0.26 × hover` alpha) beneath the white edge, so the
selected-tile glow has a lighter sibling. The selected tile stays pinned
(no lift) to keep the grid stable while choosing. Covered by
`test_theme_swatch_lifts_and_glows_on_hover`; `test_kali_theme.py` and
`test_ui18_design_language.py` remain green.

## 36. Accent swatches match the theme tiles (2026-12-28)

The accent-colour chips beside the theme grid were given the same hover
response as `ThemeSwatch`: a 1.2 px lift toward the pointer and a 0.5 px
radius growth while the accent ring fades in. The selected chip stays pinned.
Keeps the picker's two swatch families behaving identically under the cursor.

## 37. Sakura theme (2026-12-28)

A second light theme joins Solar: **Sakura** — blush ivory canvas (`#fbf6f7`),
plum ink (`#2c1f26`), deep rose accent (`#b8345c`) and a blossom aurora ribbon
(rose → orchid → periwinkle). Registered in `THEMES`, `LIGHT_THEMES`,
`PALETTES`, all four material packs (depth lattice `#d98aa4`, motion 0.93×,
5 panes, softer foreground shafts), the chat ambient spec, the theme picker,
Settings list, View → Appearance menu, palette commands and theme cycling.

The pass also removed the last hard-coded `("light", "solar")` checks in the
room: ambient backdrop, foreground atmosphere and volumetric stage now ask
`theme_is_light()` so any future light theme inherits the quiet light materials.
`test_sakura_theme.py` checks registration everywhere, QSS balance, WCAG AA
contrast for body text, muted text and accent, plus the light-room helpers;
`test_luminous_depth.py`'s material enumerator now includes it.

Live captures confirm the theme reads cleanly: the rose primary CTA, pink
volumetric panes, blossom rim on the active editor group and the gradient
welcome title. Screenshots:
`docs/screenshots/theme-sakura-editor.png`,
`docs/screenshots/theme-sakura-welcome.png`.

Sakura also got its own generated room plate — a `RoomPalette` entry in
`scripts/generate_art_assets.py` (blush base, rose/orchid/periwinkle ribbons,
seed 31) rendered to `assets/images/aurora-room-sakura.jpg` (71 KB) and wired
via `ROOM_THEME_FILES`, so the welcome room, theme swatch preview and splash
show a sakura-tinted environment instead of borrowing the Light plate.

## 38. Theme registry guard (2026-12-28)

Adding a theme means touching six registries plus the picker, menus and palette
commands. `tests/ui/test_theme_registry.py` now enforces the contract for every
concrete theme in `THEMES`: present in `PALETTES`, the swatch strip, the depth
/ motion / volumetric / foreground material packs and the chat ambient specs;
resolvable through `resolve_theme`; producing accent/bg/text tokens; and
generating a brace-balanced QSS that carries its accent. Any new theme that
misses a surface fails this test instead of shipping half-wired.

## 39. Depth preview is keyboard-operable (2026-12-28)

The clickable Depth Preview card in Settings was mouse-only. It now takes
strong focus, activates cycling on Enter / Return / Space, carries an
accessible name ("3D depth preview — press Enter to cycle depth level") and
paints an `accent_soft` focus ring around its rounded card while focused.
Covered by `test_depth_preview_cycles_from_keyboard`.

## 40. Theme swatch hover previews the depth card (2026-12-28)

`ThemeSwatch` now emits `hovered(key)` on enter and `hovered("")` on leave;
`ThemePicker` forwards it and `SettingsWorkspace` uses it to retint the Depth
Preview card to the hovered theme without changing the selection, then snaps
back to the current theme when the pointer leaves the grid. The same preview
fires on keyboard focus (`focusInEvent` / `focusOutEvent`) so arrow-key
auditioning matches the pointer. Covered by
`test_theme_hover_previews_the_depth_card` and
`test_theme_focus_previews_the_depth_card`.

## 41. Accent chips preview the depth card (2026-12-28)

Same audition idea for colour: `AccentSwatch` emits `hovered(key)` (enter,
leave, focus in/out), `AccentPicker` forwards it, and `SettingsWorkspace`
retints the Depth Preview card's accent via `DepthPreview.set_accent()` (using
`with_accent(tokens_for(theme), hex)`) without changing the selection. The
selected accent is also applied whenever the card re-syncs theme/depth/reduced
motion, so the preview no longer drops the chosen accent. Covered by
`test_accent_hover_previews_the_depth_card`.
