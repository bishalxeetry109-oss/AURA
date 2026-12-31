# Agent benchmark as a quality gate (Stage 37)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## What changed

- **New benchmark task**: `reject_secret_path` — a proposal targeting `.env`
  must be refused by the workspace-secret protection.
- **Local quality gate**: `scripts/check.py` runs `scripts/benchmark_agent.py`
  in both fast and full modes (before the test suites).
- **CI**: the `unit` job runs the benchmark before the unit tests.

## Verification

| Check | Result |
| --- | --- |
| `python scripts/benchmark_agent.py` | 7/7 passed (~413 ms) |
| `pytest tests/unit/test_agent_benchmark.py -q` | 2 passed |
| `ruff check` on changed files | All checks passed |

## Files changed

- `scripts/benchmark_agent.py` — `reject_secret_path` task
- `scripts/check.py` — benchmark step in fast/full quality gates
- `.github/workflows/ci.yml` — benchmark step in the unit job
- `docs/agent-benchmark-quality-gate-2026-12-29.md`
