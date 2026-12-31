# `ide_run_checks(kind="typecheck")` ran mypy without a target (Stage 27)

_Date: 2026-12-28 (17:00–17:15 NST) · Branch `main`, HEAD `0f84f8d8`_

## Defect

A smoke test of the recently added check kinds against this repository showed
`ide_run_checks(kind="typecheck")` failing immediately:

```
Check command: mypy — failed (exit 2)
usage: mypy [-h] ... [-m MODULE] [-p PACKAGE] [-c PROGRAM_TEXT] [files ...]
mypy: error: Missing target module, package, files, or command
```

`IdeContext._check_command` built `[python, "-m", "mypy"]` with no path when no `target` was
given, so the model always received a mypy usage error (exit 2) for any workspace using mypy,
even when the code was clean. `ruff check` has a default target (`.`) but mypy requires one.

## Fix

[`src/aura/integrations/ide_context_server.py`](../src/aura/integrations/ide_context_server.py)
(`_check_command`, typecheck branch): the mypy command now always carries a target —
`target_rel` when provided, otherwise `.` (the workspace root). The label mirrors this
(`mypy .` or `mypy <target>`).

## Verification

- `tests/unit/test_run_checks.py` — new
  `test_typecheck_command_includes_a_target_for_mypy`: with mypy present, typecheck without a
  target produces `["-m", "mypy", "."]` / label `mypy .`, and with a file target the file is
  appended.
- Smoke test on this repo:
  - `run_checks(kind="typecheck")` (whole repo) now runs mypy on `.`;
  - `run_checks("src/aura/core/config.py", "typecheck")` → `Check command: mypy
    src/aura/core/config.py — passed (exit 0) / Success: no issues found in 1 source file`.
  - `run_checks(kind="lint")` → `ruff — passed (exit 0)` (unchanged).
- `python -m pytest tests/unit/test_run_checks.py -q` → 11 passed; ruff clean.

## Note

Running mypy over the whole workspace (`.` target) can be slow on big repositories; the model
can pass a file `target` to narrow it. The 180 s timeout and cancel flag apply as for any
check.
