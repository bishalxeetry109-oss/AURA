# KALI Stage 07 — Repository cleanup, architecture simplification & startup optimization

Date: 2026-12-29
Branch: `feat/agent-chat-3d` at `768a53e3` (working tree uncommitted; all prior
Stage 01–06 changes preserved)

## 1. Initial repository state

- HEAD `768a53e3` (`feat/agent-chat-3d`); the working tree already carried
  Stages 01–06 uncommitted.
- Read `docs/kali-stage-05-native-kilo-only.md` and
  `docs/kali-stage-06-native-kilo-certification.md` before editing.
- Another process edited some files in this working tree during the pass
  (`chat_panel*.py`, `core/config.py`, `core/tool_profile.py`,
  `tests/ui/test_workspace_switch_isolation.py`, `chat_cards.py`). Every Stage
  07 edit was re-checked afterwards and is still present.
- Never reset, cleaned, stashed, reverted, committed or switched branches.

## 2. Architecture and dependency findings

Repository size: 289 Python modules under `src/aura/`.

- Static import graph: two remaining cycles, both documented in Stage 02:
  `code_editor <-> code_editor_workers` (the worker is a lazy/type-only
  reference) and `change_proposals <-> file_application` (lazy import inside a
  function).
- Highest fan-in: `aura.ui.qt` (139), `aura.ui.theme.tokens` (61),
  `aura.ui.motion` (44), `aura.ui.widgets.file_icons` (36), `aura.core.config`
  (20).
- No module is orphaned: every module is imported by a live module, or is a
  documented dynamic/discovery entry point (`aura.__main__`,
  `aura.core.test_daemon_worker`, `aura.core.py_debug_bridge`).

Duplicate/redundant implementations were examined: the leftover Stage 04/05
tool infrastructure had already been removed; no further custom agent runtime,
tool dispatcher or duplicate inference loop was found.

## 3. Confirmed dead code removed

Only two product modules had zero production references (they were imported
only by tests):

- `src/aura/core/fast_apply.py` — SEARCH/REPLACE fast-apply engine; no caller
  in `src/`, no dynamic reference. Removed with its 3 tests in
  `tests/unit/test_speed_features.py`.
- `src/aura/core/ripgrep_search.py` — ripgrep wrapper; search tooling in the
  IDE does not use it (no caller in `src/`). Removed with
  `tests/unit/test_ripgrep_search.py`.

Scripts proven dead after Stage 05/06:

- `scripts/benchmark_stage02.py` (deleted in Stage 06; referenced removed APIs)
- `scripts/evaluate_model_compat.py` (removed the `ensure_local_agent` call)
- `scripts/measure_prompt_overhead.py`, `scripts/verify_stage06_9_1_live.py`,
  `scripts/verify_stage06_9_1_workflow_live.py` (deleted in Stage 05)

Earlier stages already removed the local agent worker, verify loop, background
agent, eval harness, duplicate providers, custom MCP servers, tool profiles and
related tests (see Stages 02, 04, 05).

## 4. Preserved infrastructure (not touched)

- Kilo ACP client/transport/session lifecycle and permission hooks.
- Ollama provider and `ollama_tool_bridge.py` compatibility adapter.
- ChangeSet validation/apply, `AgentChangeTracker`, checkpoints, transaction
  journal, rollback, startup recovery.
- Workspace isolation, approval UI, path containment helpers, cancellation.
- Editor, tabs, LSP, git, explorer, search, terminal, themes, shortcuts.
- All existing diagnostics and tests for live behavior.

## 5. Startup bottlenecks and optimization

Measured with the offscreen harness (`~/.capy/work/startup07.py`, fresh state
dir per run) after the cleanups:

| Step (same machine, offscreen Qt) | Run 1 | Run 2 | Run 3 |
| --- | ---: | ---: | ---: |
| PySide6/Qt import | 0.89 s | 0.76 s | 0.89 s |
| Module imports (incl. Qt, `import aura.app`) | 2.79 s | 2.79 s | 1.83 s |
| `AppState.initialize()` | 72 ms | 32 ms | 63 ms |
| `MainWindow` construction | 1.95 s | 2.36 s | 1.94 s |
| First painted frame | 2.27 s | 3.54 s | — |
| Threads / RSS | 4 / 223 MB | 4 / 222 MB | 5 / 213 MB |

The machine is shared and timings vary by up to ±40 % run to run; the Python
import alone measured 2.15–3.06 s across fresh processes.

`cProfile` of `MainWindow(state)` construction (2.79 s total in the profiled
run) shows what the window build is actually made of:

| Hotspot | Cumulative | On main thread? |
| --- | ---: | --- |
| Kilo discovery worker (`chat_workers.run` → `kilo_cli.status` → `subprocess.run`) | 2.19 s | no — runs on a `QThread` |
| `_apply_theme` → `QWidget.setStyleSheet` (7 calls) | 0.94 s | yes |
| `main_window_rail._build_rail` | 0.18 s | yes |
| `git_panel.__init__` | 0.17 s | yes |
| `chat_panel.eventFilter` (12.5k calls) | 0.16 s | yes |
| Ollama `list_models` probe | 0.18–0.85 s | no — daemon thread |

So model discovery does **not** block startup: the wrapper instrumentation
recorded 0 main-thread calls and 2 worker-thread calls. The dominant
main-thread cost of the window build is Qt stylesheet application, which is
a visual-parity risk and is left for a dedicated theme stage.

Optimization applied: lazy-import the on-demand dialogs so they are no longer
in the startup import graph:

- `aura.ui.dialogs.model_dialog.ModelDialog` — imported inside
  `MainWindow.open_model_dialog()`.
- `aura.ui.widgets.command_palette.QuickOpenDialog` — imported inside
  `MainWindow.show_quick_open()`.
- `aura.ui.widgets.diff_review.DiffReviewDialog` —
  `TYPE_CHECKING`-only in `main_window.py`; `DiffReviewDialog` and
  `ChangeSetReviewDialog` imported inside the two AI-action handlers in
  `main_window_ai_actions.py`.

Evidence: after `import aura.app`, `aura.ui.dialogs.model_dialog` and
`aura.ui.widgets.diff_review` are no longer in `sys.modules` (they were
previously pulled in by `main_window`), so they no longer load before the
window can paint. Measured incremental import cost avoided: **13–17 ms** across
three runs (importing both dialogs after `aura.app`). That is a small,
structural win — the whole-process `import aura.app` timing on this shared
machine is dominated by noise (2.15–3.06 s across fresh processes) and cannot
be used to claim a large speed-up.

### Remaining measured startup work (not changed in this stage)

- `_apply_theme` costs 0.94 s across 7 `setStyleSheet` calls; changing theme
  application is high-risk for visual parity.
- Kilo discovery (`kilo_cli.status`/`available_models`, ~2.2 s) and the Ollama
  health probe run on worker threads, not on the paint path.

## 6. Native Kilo permission boundary (Stage 06 verification)

- `KiloConfigManager.ensure_native_permissions()` still writes
  `permission: {edit: ask, write: ask, bash: ask}` when missing and preserves
  explicit user values.
- Added `tests/unit/test_native_permissions.py` covering defaults, idempotence
  and preservation of explicit values.
- Live verification in Stage 06: with the native `ask` config, a write produced
  an ACP `PermissionRequest` and rejecting it prevented the write.
- Workspace switching keeps working on the same project config; no code path
  disables the permission settings.
- Verified in Stage 07 that `src/aura/integrations/kilo_config.py`
  (`ensure_native_permissions`) is the only writer of the project `kilo.json`
  `permission` key; `acp_protocol.py` occurrences are the ACP
  `session/request_permission` protocol, not config writers.
- **Outstanding limitation:** native Kilo writes still land directly on disk
  after permission approval and are not mediated by a ChangeSet. KALI detects
  the changed files after the turn and creates a checkpoint for rollback, but
  per-file ChangeSet review is not auto-created for native edits.

## 7. Files changed / deleted in Stage 07

Deleted:

- `src/aura/core/fast_apply.py`
- `src/aura/core/ripgrep_search.py`
- `tests/unit/test_ripgrep_search.py`

Modified:

- `src/aura/ui/main_window.py` — lazy dialog imports, `TYPE_CHECKING` import
  for diff review.
- `src/aura/ui/widgets/main_window_ai_actions.py` — lazy diff-review imports.
- `tests/unit/test_speed_features.py` — removed tests for deleted `fast_apply`.

Added:

- `tests/unit/test_native_permissions.py`
- `docs/kali-stage-07-repository-cleanup-and-startup-optimization.md`

## 8. Regression test results

- `python -m pytest tests/unit` — **838 passed, 3 skipped, 1 deselected**
  (841 collected).
- `python -m pytest tests/ui -n 4 --dist loadfile --continue-on-collection-errors`
  — **1360 passed, 3 skipped, 1 failed** of 1364 collected. The single failure,
  `tests/ui/test_ui18_design_language.py::test_narrow_window_compacts_status_bar_and_command_center`,
  is an xdist scheduling flake: it passes standalone (`1 passed` in 8.6 s) and
  is unrelated to the Stage 07 changes (it asserts status-bar button
  visibility after a resize).
- Focused suites run together (exit 0, 254 tests): `test_checkpoints`,
  `test_kilo_acp`, `test_kilo_cli`, `test_kilo_config`,
  `test_kilo_permissions_verify`, `test_kilo_process`,
  `test_native_permissions`, `test_ollama_tool_bridge`,
  `test_ollama_integration`, `test_permissions`,
  `test_stage06_1_change_proposals`, `test_stage06_4_kilo_change_proposals`,
  `test_stage06_5_4_durable_recovery`, `test_stage06_5_6_workspace_arbitration`,
  `test_stage06_5_9_durable_changesets`, `test_workspace`.
- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src scripts tests` — clean.

## 9. Known limitations / remaining technical debt

- Native Kilo writes bypass ChangeSet review (documented above).
- Theme stylesheet application is a measurable chunk of main-window
  construction time.
- `aura.ai.openai_stream` is diagnostic-only (probe script + test).
- `pydantic` config import is the largest single import dependency.
- Stage 01–07 report numbering overlaps with earlier docs; a docs index would
  help.

## 10. Recommended next stage

**Stage 08 — Native-write review hardening.** Focus on the outstanding safety
limitation: capture changed files before/after a Kilo turn into a reviewable
ChangeSet-like diff with one-click revert from KALI's Changes panel, without
introducing any custom agent tool or MCP server. Secondary: a focused
theme/QSS application optimization pass for main-window construction.
