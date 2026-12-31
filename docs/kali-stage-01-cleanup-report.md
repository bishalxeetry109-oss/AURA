# KALI Stage 01 — Safe Repository Cleanup Report

Date: 2026-12-29
Branch: `feat/agent-chat-3d` at `768a53e3`
Scope: evidence-based dead-code audit and low-risk cleanup only. No architecture
rewrite, no file deletion, no changes to the Kilo ACP runtime architecture.

## 1. Baseline repository state

- Working tree contained substantial pre-existing user work: modified tracked
  files and many untracked tests/docs. All of it was preserved; no Git reset,
  clean, stash, checkout, revert, commit, push, or branch switch was run.
- Toolchain observed:
  - Python 3.13.4
  - Node v24.14.0
  - Ruff 0.16.10
  - pytest 9.1.1
  - vulture 2.16 (used for static unused-symbol audit)
- Baseline quality gates before edits:
  - `python -m ruff check .` — all checks passed.
  - `python -m compileall -q src tests` — exit 0.
  - Full test suite `python -m pytest -q` — exit 0, 100% progress, no failures
    (serial baseline took ~1319 s on this machine; pre-existing Qt deprecation
    and coroutine-never-awaited warnings only).
- Pre-existing failures: none recorded in the serial baseline.

## 2. Audit performed

All files under `src/`, `tests/`, and `scripts/` were inspected through static
analysis and cross-reference checks:

- Ruff (`E`, `F`, `I`, `B`, `UP`) for unused imports/lint issues — clean.
- Vulture at 80% and 60% confidence over `src/` and `scripts/`.
- Cross-reference token-count verification of every unused-symbol candidate
  against all Python/JavaScript files in `src/`, `tests/`, and `scripts/`.
- AST import-graph reachability from application entry points and tests.
- AST duplicate-function-body scan.
- Referenced-asset scan for files in `src/aura/ui/assets/`.
- Configuration-field usage scan across `src/`, `tests/`, and `scripts/`.
- Third-party import scan against `pyproject.toml` dependencies.
- Two-module import cycle scan.

Key audit results:

- Unused imports: none (Ruff F401 clean).
- Unused locals reported at 100% confidence by vulture were all framework API
  contract parameters or overrides in use (`bdb` trace hooks, `HTMLParser`
  handlers, `QWebEnginePage.acceptNavigationRequest`, `ProcessSupervisor.resize`
  API parameters). They were intentionally preserved.
- Unused function/method/class candidates from vulture were checked against the
  whole repository. The only ones with zero static call sites are dynamic Qt,
  `bdb`, `HTMLParser`, and `BaseHTTPRequestHandler` overrides; no dead
  function/class was removed.
- Static reachability flagged only dynamically imported modules
  (`aura.core.repo_rules`, `aura.core.verify_cache`, `aura.core.py_debug_bridge`
  launched with `python -m`, automation/theme packages). All are live and were
  preserved.
- Assets apparently unreferenced by name are loaded dynamically (`nav_*.svg` via
  `f"nav_{name}"`, bundled fonts via directory glob). All preserved.
- No files were deleted.

## 3. Duplicate code eliminated

1. **ACP JSON-RPC ID validation**
   - Was duplicated as `_valid_id` in `acp_protocol.py`, `acp_transport.py`, and
     `kilo_acp.py`.
   - Consolidated into one public helper `valid_rpc_id` in
     `src/aura/integrations/acp_protocol.py`; the two runtime modules import it
     instead of carrying their own static copy.
   - No protocol behavior changed.

2. **Session relative-time formatting**
   - Was duplicated identically in `sessions_sidebar.py` and
     `session_history.py`.
   - Extracted to `src/aura/ui/widgets/time_format.py` as `relative_time` and
     imported by both widgets.

## 4. Files modified / added / removed

Added:

- `src/aura/ui/widgets/time_format.py`
- `docs/kali-stage-01-cleanup-report.md`

Modified:

- `src/aura/core/config.py` — removed two unused settings fields:
  `AISettings.embed_enabled` and `KiloSettings.prefer_project_config`. Both had
  zero reads or writes across the repository. Pydantic ignores existing legacy
  JSON keys, so old config files keep loading.
- `src/aura/integrations/acp_protocol.py` — added shared `valid_rpc_id`.
- `src/aura/integrations/acp_transport.py` — use shared `valid_rpc_id`.
- `src/aura/integrations/kilo_acp.py` — use shared `valid_rpc_id`.
- `src/aura/ui/widgets/sessions_sidebar.py` — use shared `relative_time`.
- `src/aura/ui/widgets/session_history.py` — use shared `relative_time`.
- `pyproject.toml` — declared `pygments>=2.17` as a runtime dependency; the
  highlighter already treats Pygments as a hard dependency and imports it
  directly, but it was previously missing from project metadata.
- `tests/unit/test_core.py` — extended legacy-config regression test to cover
  the two removed settings.

Removed:

- No files removed. No broad deletions or renames.

## 5. Dependencies

- Removed: none. All declared runtime and dev dependencies are referenced.
- Added: `pygments>=2.17` (previously an undeclared runtime import).
- Optional/guarded imports (`numpy`, `tree_sitter`, `PyQt6`) remain optional and
  are not declared as hard dependencies.

## 6. Architecture review

The existing service/UI/adapter structure was preserved. Findings recorded for
later stages rather than risky refactors now:

- Four two-module import cycles exist:
  - `aura.core.change_proposals` ↔ `aura.core.file_application`
  - `aura.ui.main_window` ↔ `aura.ui.widgets.main_window_rail`
  - `aura.ui.main_window` ↔ `aura.ui.widgets.main_window_titlebar`
  - `aura.ui.widgets.code_editor` ↔ `aura.ui.widgets.code_editor_workers`
- Small JSON-RPC `_result`/`_error` helpers are still duplicated between
  `ide_context_server.py` and `proposal_tool_server.py`.
- No service layers or lifecycle code were changed, so existing behavior and
  safety boundaries remain intact.

## 7. Verification

Ruff and compile checks after all edits:

- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src tests scripts` — exit 0.

Targeted tests run after each cleanup batch (all exited 0):

- `tests/unit/test_acp_protocol.py`, `tests/unit/test_kilo_acp.py`,
  `tests/unit/test_acp_replay_pipeline.py`, `tests/unit/test_core.py`,
  `tests/unit/test_settings_sync.py`
- `tests/ui/test_sessions_sidebar.py`, `tests/ui/test_history.py`
- `tests/ui/test_main_window.py`,
  `tests/unit/test_stage06_4_kilo_change_proposals.py`,
  `tests/unit/test_ollama_and_kilo_upgrades.py`,
  `tests/ui/test_chat_panel_kilo_wiring.py`
- `tests/ui -m serial_qt` — passed.

Full suites:

- Baseline serial full suite: exit 0.
- Final serial full suite `python -m pytest -q`: exit 0, 100% progress, no
  failures (pre-existing warnings only).
- Parallel exploratory run (`pytest -q -n 4 --dist loadfile`) exposed three
  timing-sensitive UI tests (`test_narrow_window_compacts_status_bar_and_command_center`,
  `test_status_bar_reports_indexing_state`, `test_ripple_plays_and_finishes`);
  all three passed when rerun serially and the full serial suite passed. These
  are pre-existing parallel flakiness, not regressions from Stage 01.

## 8. Performance / resource observations

No optimization was applied because there was no measured regression evidence;
all caches found are bounded (`lru_cache` sizes 64, 256, 1024, 65536; no
unbounded cache found).

Measured on this machine for future comparison:

- Import `aura.app`: ~2.23 s.
- Offscreen `MainWindow` smoke test (temporary config/data dirs): window title
  `KALI IDE`, startup ~12.06 s.

## 9. Remaining technical debt and risks

- Existing uncommitted user changes are extensive and were not disturbed.
- Import cycles listed above should be addressed in a focused stage with
  explicit regression coverage.
- Duplicate JSON-RPC envelope helpers remain in the two MCP servers.
- Parallel UI test timing flakiness should be stabilized before relying on
  `-n` runs as a gate.
- `QWebEnginePage.acceptNavigationRequest`, `bdb` hooks, and Qt event handlers
  remain unannotated framework overrides; they are intentionally kept.
