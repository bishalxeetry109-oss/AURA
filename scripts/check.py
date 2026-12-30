"""Run the local quality gate: lint, tests, byte-compile.

Usage:
    python scripts/check.py            # full unit + UI suite
    python scripts/check.py --fast     # lint + unit suite + compile
Exit code is non-zero if any step fails.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FAST_STEPS: list[tuple[str, list[str]]] = [
    ("lint", [sys.executable, "-m", "ruff", "check", "."]),
    ("agent benchmark", [sys.executable, "scripts/benchmark_agent.py"]),
    ("unit tests", [sys.executable, "-m", "pytest", "tests/unit", "-q"]),
    ("compile", [sys.executable, "-m", "compileall", "-q", "src", "scripts"]),
]
FULL_STEPS: list[tuple[str, list[str]]] = [
    ("lint", [sys.executable, "-m", "ruff", "check", "."]),
    ("agent benchmark", [sys.executable, "scripts/benchmark_agent.py"]),
    ("tests", [sys.executable, "-m", "pytest", "-q"]),
    ("compile", [sys.executable, "-m", "compileall", "-q", "src", "scripts"]),
]


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the local quality gate.")
    parser.add_argument("--fast", action="store_true", help="Run lint, unit tests, and compile only.")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    stages = FAST_STEPS if args.fast else FULL_STEPS
    failed: list[str] = []
    for name, cmd in stages:
        print(f"== {name}: {' '.join(cmd[1:])}", flush=True)
        result = subprocess.run(cmd, cwd=ROOT)
        print(f"   exit {result.returncode}", flush=True)
        if result.returncode != 0:
            failed.append(name)
    if failed:
        print(f"\nFAILED: {', '.join(failed)}")
        return 1
    print("\nAll local checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
