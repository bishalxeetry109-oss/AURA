# Premium 3D dialog headers — shared pointer light

_Date: 2026-12-28 · Scope: `src/aura/ui/widgets/living_chrome.py`,
`src/aura/ui/widgets/diff_review.py`, `src/aura/ui/widgets/timeline_view.py`,
`tests/ui/test_dialog_pointer_light.py`_

## 1. Why dialog headers need the same light source

The title strip, dock headers, editor tab strip and command capsule all share
one pointer-tracked light (`ChromePointerLight` + `paint_pointer_glow`): a
soft accent bloom pooled under the cursor x with a narrow top-edge glint.
Dialogs were the last high-level surfaces still outside that lighting model.

In the 3D grammar, every raised object must agree on one light source. A
dialog header is a raised glass card in the L4 overlay layer, so it should
carry the same light. To keep the motion self-contained, `ChromePointerLight`
now supports an **auto-tick** clock so headers outside the main shell don't
depend on the shell's ambient timer.

## 2. What shipped

- **`ChromePointerLight(auto_tick=True)`** — owns a 50 ms timer that starts on
  `showEvent`, stops on `hideEvent`, and stops/restarts with
  `set_animated(False/True)`. Existing host-driven usage is unchanged.
- **`attach_pointer_light(host, tokens=None)`** — helper that resolves the
  active palette, creates an auto-ticking overlay, and shows it.
- **Diff Review dialog** — `_header_light` attached to its `reviewHeaderCard`.
- **Timeline Version Diff dialog** — `_header_light` attached to its
  `timelineDiffHeader`.
- `PageHeader`-based dialogs (Session History, Models) keep their existing
  aurora pointer parallax — the same light grammar inside the hero wash.

## 3. Verification

- `tests/ui/test_dialog_pointer_light.py` (4 tests): auto tick starts while
  visible, tracks the pointer, stops on hide and under reduced motion, and
  both dialog header cards host the overlay.
- `test_living_chrome`, `test_review_surface_upgrade` and
  `test_auxiliary_surfaces_upgrade` remain green; `ruff check` is clean.
