"""Stage 06.8 release-readiness verification entry point.

Usage:
    python scripts/verify_stage06_8.py
    python scripts/verify_stage06_8.py --quick
    python scripts/verify_stage06_8.py --live

The default runs static checks, focused workflow tests, the full unit suite, and
the offscreen UI suite. Live Kilo/Ollama certification only runs with --live.
Failure of any selected step makes the process exit non-zero; tests are not
suppressed and pytest's skip summary is preserved in the output.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _base_env() -> dict[str, str]:
    env = os.environ.copy()
    src = str(ROOT / "src")
    env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


def _commands(args: argparse.Namespace) -> list[tuple[str, list[str], dict[str, str]]]:
    env = _base_env()
    focused = [
        sys.executable,
        "-m",
        "pytest",
        "-o",
        "addopts=--tb=short -q",
        "tests/unit/test_stage06_5_8_e2e_workflow.py",
        "tests/unit/test_stage06_5_9_durable_changesets.py",
        "tests/unit/test_stage06_7_1_integration_gaps.py",
    ]
    unit = [
        sys.executable,
        "-m",
        "pytest",
        "-o",
        "addopts=--tb=short -q",
        "tests/unit",
    ]
    ui_env = dict(env, QT_QPA_PLATFORM="offscreen")
    ui = [
        sys.executable,
        "-m",
        "pytest",
        "-o",
        "addopts=--tb=short -q",
        "tests/ui",
    ]
    steps: list[tuple[str, list[str], dict[str, str]]] = [
        ("compile", [sys.executable, "-m", "compileall", "-q", "src", "scripts", "tests"], env),
        ("lint", [sys.executable, "-m", "ruff", "check", "src", "scripts", "tests"], env),
        ("focused-workflow", focused, env),
        ("unit", unit, env),
    ]
    if not args.quick:
        steps.append(("ui", ui, ui_env))
    if args.live:
        live_env = dict(env, KALI_STAGE06_8_LIVE="1")
        steps.insert(
            0,
            (
                "live-kilo-certification",
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-o",
                    "addopts=--tb=short -q",
                    "-s",
                    "tests/integration/test_stage06_8_live_kilo_certification.py",
                ],
                live_env,
            ),
        )
    return steps


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Skip the long offscreen UI suite (focused, unit, and static still run).",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Include opt-in live Kilo ACP/Ollama certification.",
    )
    args = parser.parse_args()

    failed: list[str] = []
    for name, command, env in _commands(args):
        print(f"\n== {name}: {' '.join(command[1:])}", flush=True)
        result = subprocess.run(command, cwd=ROOT, env=env)
        print(f"   exit {result.returncode}", flush=True)
        if result.returncode != 0:
            failed.append(name)
    if failed:
        print(f"\nFAILED: {', '.join(failed)}")
        return 1
    print("\nAll selected Stage 06.8 checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
