# Phase 4 — Frontend test coverage (first pass)

_Date: 2026-12-27 · Branch `main`, HEAD `2cf13abe` (no commits, pushes, resets or stashes)._

## Scope

Close direct-test gaps for frontend-adjacent modules that had zero test references, starting
with the small pure modules and the panel/service smoke surface. Chat-panel decomposition
(C-14) is a separate, larger change and is not part of this pass.

## Tests added

### `tests/unit/test_frontend_units.py` (7)

- `aura.ai.model_registry`: every provider has a label, presets match their provider, all
  preset providers are known, unknown provider has no presets, label fallback.
- `aura.core.title_generation`: `_fallback_title` normalisation / truncation / short input;
  `_looks_titled` rules; `maybe_generate_title` no-ops for titled/empty sessions and runs a
  background job once (joining a real thread with a timeout).
- `aura.core.test_daemon_worker`: empty-target request short-circuit and a request routed
  through a monkeypatched `pytest.main` with argv/cwd/output checks.

### `tests/ui/test_frontend_panels_smoke.py` (5)

- `PreviewPanel`: mode switching, workspace wiring, runtime check text, external URL open
  (with `QDesktopServices.openUrl` monkeypatched) and `http://` normalisation.
- `ChangesPanel`: constructs on a throwaway `Storage`, refreshes, selects no record.
- `AutomationPanel`: constructs from `AppState` (app_state fixture) and refreshes.
- `ChatComposer` (`_TaskInput`): slash commands, slash popup match, `@`-mention popup for a
  file provider, popup hidden for plain text.
- `ProviderHealthService`: construct / `is_running` property / cancel / shutdown lifecycle.

## Second pass tests (same day)

### `tests/ui/test_remaining_modules.py` (4)

- `PythonDebugSession`: plain line → `output`, sentinel JSON dispatch for `stopped`
  (sets paused), `evaluated`, and `finished` (emitted once).
- `file_icons`: folder open/closed, file icons for code/markdown/env, named UI icon,
  unknown UI icon returns null, icon caching identity.
- `AutomationService`: scheduler starts a timer, `_poll` invokes the due-check callback,
  `shutdown` deactivates the timer.
- `AIAssistantService`: `generate_commit_message` refuses without a configured model and
  `cancel_all` returns an int.

### `tests/ui/test_chat_panel_ui_smoke.py` (1)

- `ChatPanel` built through `ChatPanelUIMixin` exposes the core controls (input, send/cancel
  buttons, chat body, model and mode selectors, approval card, context bar, budget chip) and
  context attach/remove toggles the context bar.

## Module reference gaps remaining

The earlier scan flagged 14 modules with zero test references. After this pass these remain:

| Module | Lines | Note |
| --- | --- | --- |
| Module | Status after second pass |
| --- | --- |
| `ui/widgets/chat_panel_ui.py` | covered by `test_chat_panel_ui_smoke.py` |
| `ui/widgets/file_icons.py` | covered by `test_remaining_modules.py` |
| `ui/widgets/automation_panel.py` | covered (first pass) |
| `ui/widgets/chat_composer.py` | covered (first pass) |
| `ui/widgets/changes_panel.py` | covered (first pass) |
| `services/ai_assistant_service.py` | covered (constructor/refusal path; worker functions still untested) |
| `ui/debug_session.py` | covered by `test_remaining_modules.py` |
| `ui/widgets/preview_panel.py` | covered (first pass) |
| `services/automation_service.py` | covered by `test_remaining_modules.py` |
| `services/provider_health_service.py` | covered (first pass) |
| `ai/model_registry.py` | covered (first pass) |
| `core/title_generation.py` | covered (first pass) |
| `core/test_daemon_worker.py` | covered (first pass) |
| `branding.py` | 14-line constant; no test needed |

No previously zero-reference module remains without a direct test.

## Verification

| Command | Result |
| --- | --- |
| `python -m pytest tests/unit/test_frontend_units.py -q` | 7 passed |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_frontend_panels_smoke.py -q` | 5 passed |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_remaining_modules.py -q` | 4 passed |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_chat_panel_ui_smoke.py -q` | 1 passed |
| `python -m ruff check` on the new files | clean |


## Full UI suite, 2026-12-28

`QT_QPA_PLATFORM=offscreen pytest tests/ui -q -n 4 --dist loadfile`:

- Run 1 (~806 s): one real failure — `test_stage05_14_mcp_project_settings.py` compared the
  generated `kali-local` tool map without the new per-call-approval `ide_run_command` ask-tool
  that concurrent work added to the agent. Fixed the expectation to include
  `panel._kilo_mcp_ask_tools(root)` with permission `ask`; file passes (4 tests).
- Run 2 (~1500 s, heavy host load): three unrelated animation/timing failures
  (`test_history_dialog_rises_on_open`, `test_compare_with_file_requires_active_editor`,
  `test_show_chat_find_fades_in`). All three files pass serially together (9 tests, 25 s).
  A different set failed in each run, so this is load-dependent animation timing on 4 workers,
  not a product regression. CI runs the suite with `-n 2 --dist loadfile`.

### Animation-timing flake under parallel workers (2026-12-28)

- Hardened three timing-sensitive tests to poll instead of fixed waits:
  `test_history_dialog_rises_on_open` (poll for the `DialogRise` child),
  `test_show_chat_find_fades_in` (wait for the fade effect to clear),
  `test_compare_with_file_requires_active_editor` (clear restored tabs, wait for the
  status message). All pass serially.
- A third `-n 4` run surfaced ten more animation assertions
  (`test_section_collapse_ghost`, `test_title_strip_keys`, `test_chat_motion`,
  `test_glass_3d_upgrade`, `test_toast_collapse`, `test_palette_close_ghost`,
  `test_history_dialog_rises_on_open`), all of which pass serially in 7 s. The failure set
  changes every run and grows with host load: these tests assert animation state after fixed
  event pumps, so a starved event loop misses the markers.
- A `-n 2 --dist loadfile` run (CI's setting) could not finish within an hour on this host
  while it was under concurrent load; it hit the command timeout with no failure summary.

Follow-up implemented: `pytest-rerunfailures` is now a dev dependency
(`pyproject.toml`) and the CI UI job runs `pytest tests/ui -q -n 2 --dist loadfile --reruns 2`.
Verified locally with a probe test that fails once and passes on retry (`1 passed, 1 rerun`)
and by running the hardened UI files with `--reruns 2` (9 passed). The remaining animation
assertions still deserve the polling treatment eventually, but CI will no longer fail on a
single starved event loop.
