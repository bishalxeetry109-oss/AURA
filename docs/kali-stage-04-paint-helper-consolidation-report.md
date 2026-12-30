# KALI Stage 04 — Paint Helper Consolidation Report

Date: 2026-12-29
Scope: frontend redundancy cleanup — consolidate duplicated custom-paint helpers
without changing widget behavior.

## 1. Changes implemented

Added `src/aura/ui/theme/paint_utils.py` with three shared helpers:

- `mix(a, b, t)` — interpolate two `QColor` values.
- `aurora(tokens)` — resolve the three-stop ambient gradient or the shared
  default `("#4d6bff", "#8b5cf6", "#22d3ee")`.
- `is_light(tokens)` — determine whether the current background is light.

Consolidated duplicate implementations owned by:

- `mix`: `send_orb.py`, `starter_tile.py`, `volumetric_stage.py`
- `aurora`: `depth_empty.py`, `foreground_atmosphere.py`, `living_chrome.py`,
  `premium_pages.py`, `welcome_hero.py`
- `is_light`: `depth_empty.py`, `starter_tile.py`, `welcome_hero.py`,
  `living_chrome.py`

The two intentionally different local helpers were preserved:

- `command_capsule._mix` (RGB-only interpolation without alpha)
- `foreground_atmosphere._is_light_tokens` (theme-aware check)

No widget APIs, signals, or paint output semantics were changed.

## 2. Verification

Executed before concurrent external workspace edits appeared:

- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src tests scripts` — passed.
- Targeted UI tests:
  - `test_ui18_design_language.py`
  - `test_aurora_motion.py`
  - `test_glass_theme.py`
  - `test_sakura_theme.py`
  - `test_status_aurora_pulse.py`
  - `test_main_window.py`
  - `test_render_smoke.py`
  - `test_foreground_atmosphere.py` — all passed.
- Full unit suite `python -m pytest tests/unit -q` — exit 0.

## 3. Blocked final verification (external concurrent work)

While this stage was running, another process modified the shared working tree
concurrently:

- `src/aura/ui/widgets/chat_panel_kilo_background.py` and
  `src/aura/ui/widgets/chat_panel_kilo_verify.py` were removed while tests
  still import them.
- `tests/ui/test_history.py` currently reports an import-order lint error from
  concurrent edits.

As a result, the full UI suite currently fails during collection with
`ImportError: cannot import name 'chat_panel_kilo_background'`. This is outside
the files touched by Stage 04 and was not reverted, per the preserve-user-changes
rule. A full serial run also once exited with code 127 without a traceback
during the UI tests; targeted reruns passed and the cause was not reproduced.

## 4. Files added / modified

Added:

- `src/aura/ui/theme/paint_utils.py`
- `docs/kali-stage-04-paint-helper-consolidation-report.md`

Modified:

- `src/aura/ui/widgets/send_orb.py`
- `src/aura/ui/widgets/starter_tile.py`
- `src/aura/ui/widgets/volumetric_stage.py`
- `src/aura/ui/widgets/depth_empty.py`
- `src/aura/ui/widgets/foreground_atmosphere.py`
- `src/aura/ui/widgets/living_chrome.py`
- `src/aura/ui/widgets/premium_pages.py`
- `src/aura/ui/widgets/welcome_hero.py`

Removed: none.
