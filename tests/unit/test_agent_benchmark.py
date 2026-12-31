"""Deterministic agent benchmark harness smoke tests."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "benchmark_agent.py"


def _load_benchmark_module():
    if "benchmark_agent" in sys.modules:
        return sys.modules["benchmark_agent"]
    spec = importlib.util.spec_from_file_location("benchmark_agent", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["benchmark_agent"] = module
    spec.loader.exec_module(module)
    return module


def test_benchmark_runs_every_seeded_task() -> None:
    module = _load_benchmark_module()
    results = module.run_benchmark()
    assert len(results) == len(module.TASKS)
    failed = [item for item in results if not item.passed]
    assert failed == [], [(item.name, item.detail) for item in failed]


def test_benchmark_cli_emits_json(capsys) -> None:
    module = _load_benchmark_module()
    assert module.main(["--json", "--task", "plan_accept"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [row["name"] for row in payload] == ["plan_accept"]
    assert payload[0]["passed"] is True
