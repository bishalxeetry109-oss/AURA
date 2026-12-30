# KALI Stage 03 — Parallel Test Verification Report

Date: 2026-12-29
Branch: `feat/agent-chat-3d` at `768a53e3`
Scope: verify the repository's test suite under parallel xdist execution and
close the remaining timing-sensitive UI tests found by that run.

## 1. Parallel suite findings

A full parallel run was executed with:

`python -m pytest -q -n 4 --dist loadfile`

Two additional UI tests failed only under parallel load:

1. `tests/ui/test_main_window.py::test_kilo_auto_controls_are_opt_in`
   - `KiloDiscoveryWorker.wait(2000)` timed out while the machine was busy.
2. `tests/ui/test_find_bar_enter.py::test_toggle_find_shows_bar_immediately_and_fades`
   - Fixed `QTest.qWait(200)` did not allow the 140 ms fade-out effect removal to
     finish under parallel load.

## 2. Fixes applied

- Increased the mocked `KiloDiscoveryWorker` completion wait bound from 2 s to
  15 s; the assertions about controls remain unchanged.
- Replaced the fixed fade wait with a bounded event-loop poll until the
  graphics effect is actually removed (1500 ms cap); the behavioral assertions
  remain unchanged.

No production source code was changed in Stage 03, and no test assertion was
weakened.

## 3. Verification

- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src tests scripts` — exit 0.
- Targeted run of the affected files under parallel xdist (`-n 2 --dist loadfile`):
  `test_main_window.py`, `test_find_bar_enter.py`,
  `test_ui18_design_language.py`, `test_minimap_ripple.py` — exit 0.
- Full serial suite after Stage 02 source changes: exit 0, no failures.
- Full parallel suite before the two test-only fixes: 2 timing failures (above);
  both now fixed and targeted parallel reruns pass.

## 4. Remaining notes

- A `PytestUnhandledThreadExceptionWarning` can surface when a parallel worker
  tears down while a background Qt worker is still exiting; it did not reproduce
  in the isolated `test_main_window.py` rerun and did not fail any test.
- The Stage 02 static-only lazy/type-checking import cycles remain documented
  and intentional.
