# KALI Stage 11 — Frontend redesign, Phase 1: workbench visual language

Date: 2026-12-30
Branch: `feat/agent-chat-3d` at `768a53e3` (all Stage 01–11 changes uncommitted)

## 1. Audit of the current frontend

- Main window: custom-painted glass workbench — activity rail (left),
  explorer dock, editor area with a bespoke `WelcomeHero` when no tabs are
  open, chat/agent dock (right), status bar, title bar command capsule.
- Theme pipeline: `aura/ui/theme/qss/base.py::build_qss()` composes ~20 layers
  (base → clean lightweight polish → chat → glass → depth → sidebar → settings
  → agent cards → chat v2) for 10 themes (`dark`, `light`, `cyber`, `cursor`,
  `aurora`, `kali`, `nord`, `solar`, `obsidian`, `sakura`, `glass` windows).
- Design tokens already exist in `aura/ui/theme/metrics.py` (space, radius,
  type scale, panel sizes, breakpoints, motion) and `palettes.py` (per-theme
  colours with WCAG contrast tests).
- Existing pixel-level widgets: `editor_tabs.py` (custom `_DepthTabBar`,
  `_DepthRim`, welcome hero), `chat_3d.py`, `sidebar_3d.py`, `command_capsule.py`,
  `ambient_backdrop.py`, `living_chrome.py`, `diff_view.py`.
- No visual regression harness; verification is via offscreen screenshots and
  the design/theme UI tests.

The foundation is already 3D/glass, so the redesign is a system-level polish
pass: one consistent chrome language across every surface, then progressively
migrating the custom widgets onto it.

## 2. Design language decisions

- **One chrome language**: every panel toolbar / dock title is a translucent
  glass strip with a single hairline separator; resting surfaces stay quiet and
  only selection, focus and hover carry the accent.
- **Pill tabs** in the editor tab strip with an accent underline on the active
  tab, so the active file is obvious without a loud fill.
- **Elevated popups**: combo dropdowns, menus and tooltips share the same
  glass card, radius and hairline; hover rows use the accent tint at 14%.
- **Quiet status bar**: every indicator is a transparent pill that only gains a
  fill/border on hover; the notification button follows the same rule.
- **Focus rings**: 1 px accent ring at 55% alpha on inputs, combos, buttons and
  rail items (visible keyboard focus without heavy outlines).
- **Slim scrollbars** and hairline splitters that light up on hover.
- **Theme-token only**: no literal colours — every value derives from the
  active theme's tokens, so the existing WCAG contrast tests keep passing for
  all themes.

## 3. Phase 1 implemented

New layer: `src/aura/ui/theme/qss/workbench.py::workbench_qss(theme, t)`,
appended last in `build_qss()` so it applies on top of every theme and with
`glass` on or off. It covers:

- `#panelToolbar`, `#editorToolbar`, `#explorerHeader`, `#chatHeader`,
  `#planHeader`, `#activityHeader`, `#contextHeader`, `#previewHeader` glass
  strips with hairline bottom border.
- `QDockWidget::title` / dock buttons.
- `#editorTabs QTabBar::tab` pill tabs, hover and selected accent underline.
- `#activityRail` / `#activityBar` glass column, rail buttons as pills with
  accent check state and focus ring.
- `QStatusBar` floating capsule, indicator pills, notification button.
- Inputs / combos / menus / list rows / buttons / splitters / scrollbars /
  tooltips / muted labels / badges / cards.
- A shared 10 px/8 px/6 px radius rhythm from `metrics.RADIUS`.

`tests/ui/test_workbench_design_layer.py` (4 tests) asserts the layer is
appended for every theme, uses theme tokens (no literal white/black), and keeps
the pill radius.

## 4. Visual verification

Offscreen capture after the change (`~/.capy/work/captures11/s11-files.png`):
the explorer, chat dock, welcome hero and status bar now share the hairline
glass strips, pill tabs/indicators and the quieter hover/selection styling;
no widget lost visibility or layout.

## 5. Test results

- `tests/ui/test_workbench_design_layer.py` — 4 passed.
- Existing design/theme suites: `test_theme_contrast.py`, `test_kali_theme.py`,
  `test_glass_theme.py`, `test_theme_switch_sweep.py`,
  `test_ui18_design_language.py` — 59 passed.
- `python -m pytest tests/unit` — **708 passed, 4 skipped, 1 deselected**
  (continued concurrent deletions in the tree keep reducing the total).
- Full UI suite (`-n 4 --dist loadfile`) first pass: 1322 passed, 3 skipped,
  11 failed. Ten were `test_qss_properties.py` rejecting the `titlebar-close-icon`
  property that Qt ignores — removed from the layer, and
  `test_qss_properties.py` + `test_workbench_design_layer.py` now pass for every
  theme (14 passed). The remaining failure,
  `test_main_window.py::test_kilo_auto_controls_are_opt_in`, was a 15 s
  discovery-worker wait on a saturated worker; it passes standalone.
- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src scripts tests` — clean.

## 6. Files changed in Stage 11 (Phase 1)

- `src/aura/ui/theme/qss/workbench.py` (new).
- `src/aura/ui/theme/qss/base.py` — compose the workbench layer.
- `tests/ui/test_workbench_design_layer.py` (new).
- `docs/kali-stage-11-frontend-redesign.md` (this report).

## 7. Phase 2 (audited, one change shipped)

Audit of the two Phase 2 targets showed most of the work already exists in the
custom widgets, so no risky repaint was needed:

- `_DepthTabBar` in `editor_tabs.py` already custom-paints pill-shaped slabs
  (`_paint_tab_slabs`), an accent underline + soft underglow on the active tab
  (`_paint_active_glow`), a hover sheen and a drag drop-rail — the same pill
  language the new QSS layer expresses for standard tab bars.
- Workbench layout persistence already exists: `MainWindow.closeEvent` writes
  `config.window` (size, maximized) and `_save_sidebar_state` (explorer/agent/
  panel visibility, widths, panel height, views), and `_restore_sidebar_state`
  restores them on startup.

The gap left was density: the new layer ignored the `density` argument. It is
now density-aware (`workbench_qss(theme, tokens, density)`), with tighter
toolbar, tab, list-row and combo padding plus smaller combo height in compact
mode; `test_compact_density_tightens_workbench_padding` covers it.

## 8. Phase 3 — bottom panel

The unified bottom panel already exists (`QTabWidget#kali-bottom-tabs` in
`main_window_dock_build.py`: Problems, Output, Terminal, Debug Console, Ports,
Git, Tasks). It was still using the older look, so it now joins the workbench
language in the same QSS layer: glass pane with a hairline top border, pill
tabs with an accent underline on the active tab and hover fill, transparent
`#panelTabCorner`. `test_bottom_panel_tab_group_uses_the_pill_language` checks
the selectors, and `test_qss_properties.py` re-validates every property across
all themes.

## 9. Phase 4 — welcome hero density

The welcome hero's floating glass shards (`_SHARDS` in `welcome_hero.py`) were
reduced from six to four, dropping the two smallest decorative shards so the
orb, title and quick-start grid carry the empty state without the background
competing for attention. The orbit ring motion, card grid and signal wiring are
untouched; `test_aurora_motion.py`, `test_hero_title_motion.py` and the
welcome-hero chip test pass (10 passed).

## 10. Phase 5 — chat cards

The chat surface's card widgets (`#kali-tool-card-3d`, `#kali-code-block-3d`,
title bars, chips and the chat header strip) now pick up the same glass card
tokens as the workbench chrome: translucent card fill, hairline border, shared
radius rhythm, accent-tinted chips and muted labels.
`test_chat_cards_use_the_shared_glass_card_tokens` covers the selectors; the
design-layer and QSS-property suites pass (17 passed).

## 11. Remaining redesign phases

1. **Welcome quick-start typography**: align the grid type scale and command
   hints with the status bar rhythm.
2. **Visual regression harness**: offscreen screenshots for each theme.

## 10. Recommended next step

Continue with Phase 4 (welcome hero density + chat card restyle on the shared
glass card tokens).
