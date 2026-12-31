# Frontend analysis and Aurora Motion + 3D hero upgrade

_Date: 2026-12-24 · Scope: `src/aura/ui/theme/**`, `src/aura/ui/motion.py`, `src/aura/ui/widgets/ambient_backdrop.py`, `src/aura/ui/widgets/welcome_hero.py`, `src/aura/ui/widgets/editor_tabs.py`, `src/aura/ui/widgets/command_palette.py`, `src/aura/ui/main_window.py`, `src/aura/ui/widgets/settings_workspace.py`_

## 1. Where the frontend stood before this pass

The shell already had VS Code/Cursor parity on layout: 32 px title strip
with command center, activity rail, docked Explorer, three-to-four editor
groups, tabs, breadcrumbs, minimap, bottom panel with Problems / Output /
Terminal / Debug Console, right-hand agent dock, and a status bar with branch,
problems, cursor, indent, encoding, EOL and language. The previous *Aurora
Glass* pass added a static frosted-glass stylesheet over a cached ambient
pixmap.

What was still missing was **life and depth**:

| Dimension | Before | After this pass |
| --- | --- | --- |
| Canvas | Cached static radial glows + beams | **Live aurora**: orbiting glows, drifting bokeh motes and a sweeping beam at ~20 fps (paused when hidden or reduced-motion) |
| Empty editor | Flat title + four stacked buttons | **3D glass hero**: animated glass orb with orbit rings, gradient display title, 2×3 glass action cards with cursor-following glare and hover lift, keyboard hint strip |
| Motion | None (only chat turn fade) | Page cross-fades on workspace switch, palette window fade, hero orb + wash clocks, hover/press micro-interactions |
| Colours | dark / light / cyber / cursor | + **Aurora Noir** theme (indigo canvas, violet primary, cyan + magenta aurora) with its own ambient spec, syntax palette and glass tokens |
| Reduced motion | Config flag used only in chat | Every new animation honours `reduce_motion` (and `AURA_REDUCED_MOTION=1`) |

## 2. What shipped

### 2.1 Live aurora canvas (`widgets/ambient_backdrop.py`)

- Cached glow sprites are blitted with smooth scaling, keeping a full
  1500×940 live frame at ~5 ms (measured offscreen) — the static frame is
  still a single cached pixmap.
- `paint_ambient(..., phase=<seconds>)`: when a phase is supplied, three
  glows slowly orbit, seven bokeh motes drift upward and twinkle, and the
  lead light beam sweeps ±7°. Omitting `phase` keeps the old static API.
- Per-theme `aurora` colour triplets added to every ambient spec.

### 2.2 3D glass hero (`widgets/welcome_hero.py`)

| Element | Technique |
| --- | --- |
| `AuroraOrb` | Glass sphere with radial body gradient, clipped ribbon swirls, two tilted orbit rings with travelling moons, specular highlight, rim-light arc and outer halo; 30 fps clock, stops when hidden |
| `GradientTitle` | Display-size text filled with the palette aurora gradient (`accent_soft → violet → cyan`) |
| `GlassCard` | Layered drop shadow, vertical glass fill, cursor-following radial glare clipped to the rounded card, accent rim, top specular line, focus ring; hover and press animate via `QVariantAnimation`; mouse + Enter/Space activate |
| `WelcomeHero` | Paints the live ambient canvas as its own stage, hosts the orb, title, subtitle, a 2×3 card grid (New File, Open File, Open Folder, Command Palette, Terminal, AI Agent) and a shortcut hint strip |

The hero keeps the `welcomeOverlay` object name so existing theme rules stay
valid, and forwards card actions through new `EditorTabs.terminal_requested`
and `EditorTabs.agent_requested` signals wired in `MainWindow`.

### 2.3 Motion primitives (`motion.py`)

- `motion_allowed(config_service)` — single gate for `reduce_motion` + env.
- `fade_in(widget)` — opacity cross-fade that clears its effect afterwards;
  used for models / history / settings page switches.
- `fade_window(widget)` — window-opacity fade for the command palette and
  quick open.

### 2.4 Aurora Noir theme (`theme/palettes.py`, `theme/tokens.py`, `theme/chat_qss.py`)

- New palette registered in `THEMES`, `PALETTES`, `resolve_theme`, the
  Appearance → Theme menu, the rail theme cycle and Settings → General.
- Its own ambient spec (canvas `#070716`, violet/magenta/cyan glows, three
  beams) and syntax palette.
- The existing glass token layer derives its translucent surfaces from the
  palette, so the new theme automatically gets full frosted chrome.

### 2.5 Main window plumbing (`main_window.py`)

- `_aurora_timer` (50 ms) drives the live phase; `_sync_aurora()` runs only
  while the window is visible and motion is allowed, and re-evaluates on
  show / theme / settings changes.
- `_fade_workspace_page()` cross-fades full-page switches.
- Theme application passes the resolved theme name to every editor group so
  the hero's ambient stage matches.

## 3. VS Code layout audit — remaining gaps

Already present: activity bar, primary side bar (left/right), panel
(bottom/right), up to four editor groups, tabs + preview tabs, breadcrumbs,
minimap, stick scroll, problems, terminal split, debug UI, command palette,
quick open, zen mode, notifications.

Not visual-design blockers, intentionally out of scope for this pass:

1. Hosted extension marketplace and extension host.
2. Settings sync across machines.
3. Layout presets / saved custom layouts (VS Code "Custom Layout").
4. Sticky-scroll symbol headers inside the minimap ribbon.

## 3b. Second pass — shell motion polish

| Surface | What changed | File |
| --- | --- | --- |
| Menu-bar brand mark | Static QLabel logo replaced by `GlowLogo` (still a QLabel with the pixmap, so API/tests stay intact): pulsing aurora halo, two counter-rotating arc rings tinted by the palette, brightens on hover | `widgets/brand_mark.py` |
| Panel dock | Opening the Problems / Output / Terminal / Debug Console dock now slides from zero height (or width when the panel sits on the right) with a 230 ms out-cubic ease, then releases the size constraint; skipped for reduced motion | `main_window.py` (`_animate_panel_reveal`) |
| Toasts | First toast into an empty stack fades in over 180 ms | `widgets/notifications.py` |
| Settings → Theme | The plain theme combo is replaced by `ThemePicker`: six painted swatch cards (Dark, Light, Cursor, Cyber, Aurora, System-split) showing each theme's ground, side bar, text lines, accent dot and aurora ribbon, with selection ring and keyboard/mouse activation. The hidden combo remains the data source for load/save | `widgets/theme_picker.py`, `widgets/settings_workspace.py` |
| Hero recents | The empty-editor hero gains a **RECENT** strip of up to four glass file chips (file-type icon, elided name · folder). Chips open the file; missing paths are filtered; the strip hides when there are none. Fed from `recent_files` and refreshed whenever a file is opened or recents are cleared | `widgets/welcome_hero.py`, `widgets/editor_tabs.py`, `main_window.py` |
| Side docks | Opening the Explorer dock slides it from zero width over 220 ms (out-cubic) before releasing the constraint; the Agent dock is shown without animation because its width is managed by the agent-rail expand/restore logic. Never runs for reduced motion or during initial layout; the release keeps any minimum width raised during the animation | `main_window.py` (`_animate_dock_reveal`) |
| Hero parallax + shards | Moving the pointer over the hero eases a pseudo-3D parallax: the orb's light source, specular highlight and orbit tilt follow the cursor, and the gradient title drifts a few pixels. Six translucent glass shards float and rotate around the hero (hidden on narrow editors). | `widgets/welcome_hero.py` |
| Accent colour picker | The accent combo becomes `AccentPicker`: a row of painted colour chips (Default aurora gradient + Indigo/Violet/Cyan/Emerald/Rose/Amber) with radial shading, hover/selected rings and keyboard activation. Hidden combo still stores the hex value for save/load and the accent re-tint layer. | `widgets/theme_picker.py`, `widgets/settings_workspace.py` |
| Panel tabs | Switching Problems / Output / Terminal / Debug Console cross-fades the incoming tab content over 160 ms | `main_window.py` (`_fade_panel_tab`) |
| Meteors | A short white meteor streaks diagonally across the live aurora canvas every ~9 seconds (1.1 s travel, fading tail via linear-gradient pen) | `widgets/ambient_backdrop.py` |
| Theme switch pulse | Picking a theme from the menu, rail cycle or palette eases the window from 84 % to 100 % opacity over 180 ms instead of snapping | `main_window.py` (`_pulse_theme_change`) |
| App palette (QA fix) | QA capture of the **Local Models** page showed it rendering light grey — unstyled native widgets (group boxes, scroll viewports, inputs) fell back to the OS light palette. `palette_for_tokens()` now builds a QPalette from the active tokens (Window/Base/Text/Button/Highlight/Link/Placeholder/Dark/Light) and `_apply_theme` sets it on the QApplication alongside the stylesheet, so every surface follows dark, light, cyber, cursor, aurora, kali and custom accents | `theme/tokens.py`, `main_window.py` |
| Layout presets | The existing titlebar / View → Layout Presets / palette presets (Default, Editor focus, Review changes, Debug session, Terminal workspace) now benefit from the dock reveal animations when they open a dock | `main_window.py` (`_apply_layout_preset`) |
| Color theme commands | Command palette now has direct `Preferences: Color Theme — Dark / Light / Cursor / Cyber / Aurora / KALI / System` entries next to "View: Cycle Theme" (VS Code parity) | `main_window.py` (`show_command_palette`) |
| Compact hero | When the editor pane is both narrow (< 620 px) and short (< 720 px) — e.g. both docks open in a minimum-size window — the hero hides the orb so the six action cards and key hints still fit without clipping; the orb returns as soon as there's room | `widgets/welcome_hero.py` (`resizeEvent`) |
| Ambient setting in hero | Turning **Ambient canvas background** off now also stops the hero's live aurora stage (flat `editor_bg` fill, no shards) and its repaint timer, mirroring the main window canvas; the setting flows through `EditorTabs.set_ambient_enabled` | `widgets/welcome_hero.py`, `widgets/editor_tabs.py`, `main_window.py` |
| Picker keyboard nav | Theme and accent pickers now support Left/Right arrows to move the selection between swatches (Enter/Space to apply), focusing the newly selected swatch | `widgets/theme_picker.py` |
| Boot fade | On first show the window eases from 0 → 100 % opacity over 260 ms (falls back to fully visible on any error; skipped for reduced motion) | `main_window.py` (`_fade_window_in`) |
| Aurora curtains | The live canvas gains three drifting aurora ribbons: sine-band curtains tinted by the theme's aurora triple, each breathing on its own phase and filled with a vertical fade to zero alpha. They sit under the bokeh motes and sweep beam, and are absent for reduced motion or when the ambient canvas is off | `widgets/ambient_backdrop.py` (`_RIBBONS`, `_paint_live_aurora`) |
| Card light sweep | Hovering a hero glass card sweeps a slanted band of white light across it once (480 ms out-cubic) as the lift and cursor glare engage, giving the tiles a polished-glass catchlight. Skipped when reduced motion is on and cleared on pointer leave | `widgets/welcome_hero.py` (`GlassCard._sheen_anim`) |
| Palette match highlight | Command palette, quick-open and symbol rows tint the fuzzy-matched characters in the active theme's accent (semi-bold span), so it is visually obvious why a row matched. `_MatchLabel.text()` still returns plain text, so existing callers and tests are unaffected | `widgets/command_palette.py` (`_MatchLabel`), `theme/tokens.py` (`accent_color`) |
| Palette result count | Both palettes (command + quick-open) show a live "N results" / "1 result" readout on the left of the footer hint, kept in sync by the list model's insert/remove signals, hidden while the list is empty | `widgets/command_palette.py` (`_FloatingPalette._refresh_count`) |
| Reduced-motion toggle | `Preferences: Toggle Reduced Motion` in the command palette flips the preference, saves config, re-applies the theme (which re-evaluates the aurora clock, hero stage, brand logo and dock/panel animations) and stays in sync with the Settings checkbox, reporting the new state in the status bar | `main_window.py` (`_toggle_reduced_motion`) |
| Card tilt shadow | The hero card's layered drop shadow now shifts opposite to the pointer's position inside the tile (normalised -1…1 on both axes), so the card reads as tilting away from the cursor's light; resets on pointer leave | `widgets/welcome_hero.py` (`GlassCard._tilt`) |
| Ambient toggle command | `Preferences: Toggle Ambient Aurora Background` flips the live aurora canvas (static frame + hero stage + repaint clock) from the palette, saves the config and keeps the Settings checkbox in sync | `main_window.py` (`_toggle_ambient_background`) |
| Regression coverage | New `tests/ui/test_motion_polish_round2.py` locks in this round: match-label tint keeps plain text, palette result count, card sheen/tilt alter the render, chip hover state, and the reduced-motion / ambient / Zen toggles flipping config plus runtime gates | `tests/ui/test_motion_polish_round2.py` |
| Toast grow-in | Each incoming toast now unfurls its height from 0 over 190 ms (out-cubic) in step with the stack's first-toast fade, so notifications unfold instead of popping; the maximum-height cap is released when the animation ends and the whole thing is skipped for reduced motion | `widgets/notifications.py` (`ToastStack.push`) |
| Welcome hero fade-in | When the last tab closes and the welcome hero reappears, it now fades in over 220 ms instead of snapping on (only on a hidden → visible transition, and only when motion is enabled) | `widgets/editor_tabs.py` (`_update_welcome`) |
| Quiet boot health probe | The 500 ms post-launch provider probe now runs quiet: the status-bar health chip still shows "checking → connected/unreachable", but the probe no longer posts transient status-bar messages that could overwrite a real user-facing message (e.g. "No previous edit location"). User-triggered checks keep their status feedback | `main_window.py` (`_boot_provider_health_probe`, `_check_provider_health`, `_on_provider_health_result`) |
| Recent files in palette | The command palette now lists up to eight `File: Open Recent — <name>` entries built from existing recent files each time it opens (VS Code parity), so re-opening a file is one palette search away. Covered by a new test in `test_motion_polish_round2.py` | `main_window.py` (`_build_command_palette`) |
| Recent folders in palette | On the same pass, up to five `File: Open Recent Folder — <name>` entries are listed for recent workspaces, opening the folder via `open_workspace` | `main_window.py` (`_build_command_palette`) |
| Swatch hover easing | Theme and accent swatches in Settings now ease their hover ring over 140 ms (border alpha and width for theme tiles; accent ring alpha for colour chips) instead of snapping, matching the hover motion used by the hero cards | `widgets/theme_picker.py` (`ThemeSwatch`, `AccentSwatch`) |
| Shard parallax | The floating glass shards around the hero now shift with the pointer parallax proportional to their size (bigger = closer = more travel, vertical factored to 0.6), so the shards read as separate depth layers around the orb and title | `widgets/welcome_hero.py` (`_paint_shards`) |
| Palette drop-in | Opening the command palette or quick open now settles into place: alongside the existing window fade, the palette grows from 18 px shorter and 10 px lower to its final geometry over 170 ms (out-cubic), giving the dialog a soft drop-in instead of a hard pop. Skipped for reduced motion | `widgets/command_palette.py` (`_FloatingPalette.showEvent`) |
| Notification centre fade | Opening the Notification Centre from the status bell now fades the dialog in over 160 ms (uses `fade_window`, gated by the motion setting) so it matches the palettes instead of snapping into view | `widgets/notifications.py` (`NotificationCenter.showEvent`) |
| Card press ease | Pressing a hero card now eases its sink (150 ms out-cubic) instead of snapping the lift down, and releasing eases back as the click fires. An `_armed` flag keeps press/release detection reliable even before the animation has ticked; clicks still emit exactly once | `widgets/welcome_hero.py` (`GlassCard._press_anim`) |
| Palette glass sweep | The palette surface is now a `_GlassSurface` frame that paints the QSS glass card plus a one-shot diagonal light sweep across the card when it opens (440 ms, clipped to the 16 px radius, motion-gated) | `widgets/command_palette.py` (`_GlassSurface`) |
| Switcher glass sweep | The Ctrl+Tab editor switcher reuses the same `_GlassSurface` for its `switcherSurface`, so its card catches the same opening light sweep as the palettes | `widgets/editor_switcher.py` |
| Dialog fade-in | History, Model Manager and Keyboard Shortcuts dialogs now fade in over 150 ms on show (`fade_window`, motion-gated), matching the palette and Notification Centre entrance | `dialogs/history_dialog.py`, `dialogs/model_dialog.py`, `widgets/keybindings_editor.py` |
| Review dialog fade-in | The proposal review, change-set review and timeline version-diff dialogs pick up the same 150 ms motion-gated fade | `widgets/diff_review.py`, `widgets/timeline_view.py` |
| Inactive window dimming | When the IDE loses focus, the top header glow and the 1 px window rim light render at half strength (`paintEvent` checks `_window_active`, updated from `ActivationChange`), so the focused window reads brighter than its background siblings | `main_window.py` (`changeEvent`, `paintEvent`) |
| Card focus ring | Keyboard focus on a hero card now draws a solid 1.6 px accent ring plus a 1 px soft outer halo (replacing the dashed line), matching the accent-ring language used by the theme swatches | `widgets/welcome_hero.py` (`GlassCard.paintEvent`) |
| Chip focus ring | Recent-file chips also mark keyboard focus now: a 1.4 px accent ring just outside the chip border, so tabbing through the hero's recent strip is visible | `widgets/welcome_hero.py` (`RecentChip.paintEvent`) |
| Recent chip motion | Hero recent-file chips replace their binary hover snap with a 160 ms eased hover (glass fill, accent border and text alpha all interpolate) plus the same one-shot slanted light sweep as the cards (420 ms, motion-gated) | `widgets/welcome_hero.py` (`RecentChip`) |
| Zen mode transition | Entering and leaving Zen Mode (Ctrl+K Z) eases the window 90 → 100 % opacity so the chrome disappearing / returning reads as a soft cross-fade rather than a snap; the shared opacity pulse helper is now parameterised by its start value | `main_window.py` (`_toggle_zen_mode`, `_pulse_theme_change`) |

## 4. Verification

- `python -m pytest tests/ui/test_aurora_motion.py` — 5 passed (theme
  registration, live ambient paint, reduced-motion gate, hero signals,
  main-window clock start/stop).
- `python -m pytest tests/unit/test_theme.py tests/ui/test_glass_theme.py
  tests/ui/test_ambient_backdrop.py tests/ui/test_render_smoke.py` — 25 passed.
- `python -m pytest tests/ui/test_vscode_shell_upgrade.py` — 14 passed.
- `python -m ruff check` on every touched file — clean.
- Offscreen captures of the welcome hero in cursor / aurora / light themes
  confirm the orb, gradient title, card grid and live aurora stage.
