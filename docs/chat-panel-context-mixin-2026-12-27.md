# Chat-panel decomposition — step 1: context mixin (C-14)

_Date: 2026-12-27 · Branch `main`, HEAD `2cf13abe` (no commits, pushes, resets or stashes)._

## Change

Moved the prompt-attachment and context-budget block out of the 5.1k-line `ChatPanel` module into
a dedicated mixin:

- **New:** `src/aura/ui/widgets/chat_panel_context.py` — `ChatPanelContextMixin` with
  `attach_context`, `_attachment_digest`, `set_attachment_freshness_provider`,
  `_refresh_stale_attachments`, `remove_context`, `set_prefilled_prompt`, `clear_contexts`,
  `_rebuild_context_bar`, `_update_budget_chip`, plus the `_format_token_count` helper.
- **`src/aura/ui/widgets/chat_panel.py`** — removed those methods (154 lines), imports the
  mixin and adds it to the MRO:
  `class ChatPanel(ChatPanelKiloMixin, ChatPanelUIMixin, ChatPanelContextMixin, QWidget)`.
  The unused `budget_summary` import and local helper were removed.

No behavior change: the method bodies are verbatim, and the composition order keeps Qt virtual
handling and attribute resolution unchanged.

## Verification

| Check | Result |
| --- | --- |
| `python -c "from aura.ui.widgets.chat_panel import ChatPanel"` (attributes present) | OK |
| `python -m ruff check` on both files | clean |
| `QT_QPA_PLATFORM=offscreen pytest tests/ui/test_chat_panel_ui_smoke.py -q` | 1 passed (slow under concurrent machine load) |
| `QT_QPA_PLATFORM=offscreen pytest tests/ui/test_attachment_freshness.py tests/ui/test_auto_context_blocks.py -q` | 11 passed |
| `QT_QPA_PLATFORM=offscreen pytest tests/ui/test_chat_editor_context.py tests/ui/test_proposal_tools_wiring.py tests/ui/test_unsaved_overlay_wiring.py -q` | 13 passed |

## Step 2 — git-strip mixin

- **New:** `src/aura/ui/widgets/chat_panel_git.py` — `ChatPanelGitMixin` with the async git
  strip block (`_refresh_git_strip`, `_start_git_strip_worker`, `_finish_git_strip_worker`,
  `_git_strip_result_is_current`, `_start_pending_git_strip`, `_on_git_strip_done`,
  `_on_git_strip_failed`, `_shutdown_git_refresh`).
- `chat_panel.py` removed the 134 lines, dropped the now-unused `_GitStripStatusWorker`
  import, and added `ChatPanelGitMixin` to the MRO.
- Verified: `test_chat_footer.py` + `test_stage06_4_3_git_refresh.py` → 8 passed; ruff clean.

## Step 3 — model/role selection mixin

- **New:** `src/aura/ui/widgets/chat_panel_model.py` — `ChatPanelModelMixin` with
  `_refresh_model_compat_chip`, `_populate_role_models`, `_on_role_changed`.
- `chat_panel.py` removed those 87 lines and added the mixin to the MRO.
- Verified: `tests/ui/test_chat_model_compat.py` → 2 passed; ruff clean.

## Line counts after steps 1–3

| File | Lines |
| --- | --- |
| `chat_panel.py` | see `wc -l` (≈4.77k, down from 5.13k) |
| `chat_panel_context.py` | ~170 |
| `chat_panel_git.py` | ~140 |
| `chat_panel_model.py` | ~95 |

## Step 4 — @-mention mixin

- **New:** `src/aura/ui/widgets/chat_panel_mention.py` — `ChatPanelMentionMixin` with
  `_mention_file_candidates`, `_scan_mention_files`, `_mention_agent_candidates`,
  `_scan_mention_agents`, `_attach_mentioned_file`.
- `chat_panel.py` removed those 121 lines and added the mixin to the MRO.
- Verified: `tests/ui/test_slash_autocomplete.py` + `tests/ui/test_attachment_freshness.py`
  → 12 passed; ruff clean.

## Step 5 — context-provider methods consolidated

Moved the seven prompt-context provider methods out of `chat_panel_kilo.py` into the
`ChatPanelContextMixin` (`set_lsp_diagnostics_provider`, `set_editor_context_provider`,
`_editor_context_for_prompt`, `_collect_lsp_diagnostics`, `set_git_context_provider`,
`_git_context_for_prompt`, `_auto_diagnostics_context` — 71 lines). The `@Slot` decorator on
`_on_verify_finished` stays in `chat_panel_kilo.py`.
Verified: `test_auto_context_blocks.py` + `test_chat_editor_context.py` → 11 passed; ruff clean.

## Step 6 — Ollama config mixin

- **New:** `src/aura/ui/widgets/chat_panel_ollama.py` — `ChatPanelOllamaMixin` with the Ollama
  URL helpers, keep-alive, reachability probe, and project Kilo config writers (364 lines moved
  out of `chat_panel_kilo.py`).
- `_OLLAMA_PROBE_TTL_SECONDS` now lives in the new module; `test_kilo_ollama_probe.py` patches
  that module's constant.
- Verified: `test_kilo_ollama_probe.py`, `test_kilo_runtime_parameters.py`, `test_kilo_config.py`
  → 10 passed; ruff clean.

## Step 7 — Kilo task start mixin

- **New:** `src/aura/ui/widgets/chat_panel_kilo_task.py` — `ChatPanelKiloTaskMixin` with
  `_start_coding_task` and `_start_kilo_task` (458 lines moved out of `chat_panel_kilo.py`).
- The `@Slot(object)` decorator on `_dispatch_acp_event` stays in `chat_panel_kilo.py`.
- Verified: `test_chat_panel_kilo_wiring.py`, `test_kilo_worker_mode.py`,
  `test_kilo_ollama_probe.py`, `test_auto_context_blocks.py` → 18 passed; ruff clean.

## Step 8 — Kilo completion mixin

- **New:** `src/aura/ui/widgets/chat_panel_kilo_completion.py` —
  `ChatPanelKiloCompletionMixin` with `_cleanup_kilo_worker`, `_release_coordinator_task`,
  `_dequeue_next`, `_record_kilo_error`, `_finalize_kilo_changes`, `_create_turn_checkpoint`,
  `_shutdown_kilo_client` (201 lines moved out of `chat_panel_kilo.py`).
- Verified: `test_chat_panel_kilo_wiring.py`, `test_kilo_worker_mode.py`,
  `test_workspace_switch_isolation.py`, `test_auto_context_blocks.py` → 24 passed; ruff clean.

## Step 9 — background-run mixin

- **New:** `src/aura/ui/widgets/chat_panel_kilo_background.py` —
  `ChatPanelKiloBackgroundMixin` with worktree agent creation, background prompt runs,
  background verification, run auditing and `_finish_task` (300 lines moved out of
  `chat_panel_kilo.py`).
- `test_history.py` now patches `_BackgroundAgentWorker` on the new module.
- Verified: `test_history.py` (20), `test_chat_panel_kilo_wiring.py`,
  `test_auto_context_blocks.py` → all passed; ruff clean.

## Steps 10–12 — verify, session and memory mixins

- **New:** `chat_panel_kilo_verify.py` (`ChatPanelKiloVerifyMixin`) — auto-verify settings,
  failure detection, `_maybe_auto_verify`, `_on_verify_finished`, `_on_verification_rerun`
  (183 lines).
- **New:** `chat_panel_kilo_session.py` (`ChatPanelKiloSessionMixin`) — mode entry, Kilo
  discovery/connect handshake, session selection and ACP session fork (119 lines).
- **New:** `chat_panel_kilo_memory.py` (`ChatPanelKiloMemoryMixin`) — per-session turn digests
  and project memory root/forget (38 lines).
- All three are composed into `ChatPanel` in `chat_panel.py`; `chat_panel_kilo.py` is now 519
  lines (from 5,134 for `chat_panel.py` + 2,120 for the kilo module at the start) and keeps
  starters, runtime models, commit/fork plumbing, ACP event dispatch, permissions, IDE session
  and prompt budget fitting.
- `tests/ui/test_chat_panel_kilo_wiring.py` gained a composition test asserting each new mixin
  owns its methods on `ChatPanel` (no duplicate definitions shadowing each other).
- Verified: 32 kilo-related UI tests passed (wiring, permissions, worker mode, proposal/verify
  wiring, smoke, runtime parameters, ollama probe, model selection); `ruff check .` clean.

## Remaining decomposition

- `_on_kilo_done` and the turn state machine stay in `chat_panel.py`; the Kilo modules now
  split cleanly by concern (task, completion, background, session, verify, memory).


## Full UI-suite observation

A full `QT_QPA_PLATFORM=offscreen pytest tests/ui -q` run after these extractions crashed at ~23%
with a Windows access violation while `tests/ui/test_history.py::test_kilo_worker_keeps_qt_event_loop_responsive`
was running a KiloWorker thread in the offscreen Qt harness (`test_history.py` line 182, worker
thread in `chat_workers.py` line 590). The same file passes alone (20 passed, ~99 s). This looks
like a Qt threading race in the long single-process UI run rather than a regression from the
mixins (the moved methods are pure Python and are covered by the focused UI tests); it should
be investigated separately (e.g. running the UI suite in shards with `pytest-xdist`).


## Full UI suite under xdist

Second run with the CI configuration (`QT_QPA_PLATFORM=offscreen pytest tests/ui -q -n 4`,
~29 min on this loaded host) completed without the segfault. Result: exit 1 with 4 failures:

- `test_go_to_last_edit_location_walks_back_through_edits` and
  `test_main_window.py::test_kilo_auto_controls_are_opt_in` — pass when run serially;
  order/parallel workers dependent.
- `test_luminous_depth.py::test_theme_lattice_density_differs_between_themes` — concurrent
  frontend work added a `solar` theme to `DEPTH_MATERIALS` without updating the test.
- `test_status_bar_chips.py::test_empty_status_chips_stay_collapsed` — concurrent status-bar
  / `living_chrome.py` edit keeps `agent_label` visible.

None of the four touch the extracted mixins; the serial crashes from the previous single-process
run did not recur under xdist.

Follow-up: the `solar` theme was added to the `DEPTH_MATERIALS` expectation in
`tests/ui/test_luminous_depth.py`, and `tests/ui/test_status_bar_chips.py` now passes after the
concurrent status-bar change settled (3 passed).
