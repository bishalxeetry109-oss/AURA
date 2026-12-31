# Phase 2 — Verification bridge (`ide_run_checks`)

_Date: 2026-12-27 · Branch `main`, HEAD `2cf13abe` (no commits, pushes, resets or stashes)._

## Why

The agent could not verify its own proposed changes: the verify loop was UI-driven only. Phase 2
lets the model run the project's detected test command and see the pass/fail output, without
exposing arbitrary shell access.

## What was added

### `ide_context_server.py`

- New read-only tool **`ide_run_checks`** (`target` optional, workspace-relative test path).
  - Command detection is fixed, never model-supplied: `pytest -q -x` when a pytest config /
    `tests/` / `pyproject` pytest marker is present, otherwise `npm test --silent` when
    `package.json` has a real test script. No shell (`shell=False` list args), no arbitrary
    executable.
  - Target validation: workspace-relative only, must resolve inside the root and exist.
  - 180 s timeout (exit code 124 on timeout), output capped to the last 6 000 characters.
  - The full result (workspace, command, exit code, ok, output, timestamp) is written to an app
    data snapshot (`check_results.json`); `ide_test_results` now prefers the newer of the IDE
    snapshot and this file, scoped to the same workspace root.
- `IdeContext(..., results_path=...)`, CLI `--results` / env `AURA_IDE_RESULTS`.

### Wiring

- `ChatPanel._kilo_mcp_specs()` passes `--results <data_dir>/check_results.json` to the
  `kali-ide-context` server.
- `ide_run_checks` is part of `READ_ONLY_TOOL_NAMES`, so it is allowlisted for the compact
  `kali-local` agent automatically (lean profile unchanged: run_checks is not in the lean set,
  so small models keep their minimal tool list).

## Tests

- `tests/unit/test_run_checks.py` (6): registration, pytest detection + target validation,
  command execution (mocked `subprocess.run`) + result snapshot round-trip, failure/truncation,
  timeout and no-test-command cases, snapshot-vs-file recency preference.
- `tests/ui/test_run_checks_wiring.py` (2): context server spec carries `--results`, allowlist
  contains `kali-ide-context_ide_run_checks`.
- Updated `tests/ui/test_stage05_14_mcp_project_settings.py` for the new `--results` argument.

## Verification

| Command | Result |
| --- | --- |
| `python -m pytest tests/unit/test_run_checks.py tests/unit/test_ide_context_state_tools.py tests/unit/test_stage06_4_4_release_audit.py tests/unit/test_ide_context_server.py -q` | 27 passed |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_run_checks_wiring.py tests/ui/test_stage05_14_mcp_project_settings.py tests/ui/test_unsaved_overlay_wiring.py tests/ui/test_proposal_tools_wiring.py tests/ui/test_lean_local_tools.py -q` | 15 passed |
| `python -m ruff check .` | All checks passed |

## Not done yet / next

- Feed the check result into the automatic verify loop / next-turn prompt context (currently the
  model must call `ide_run_checks` itself, or read `ide_test_results`).
- Live certification with Kilo + Ollama calling `ide_run_checks`.
- Optional `package.json` script allowlist beyond the default `test` script.
