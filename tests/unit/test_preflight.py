"""F-12: environment preflight script for the coding agent."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "preflight.py"


def _load():
    spec = importlib.util.spec_from_file_location("preflight_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_render_marks_ok_and_fail_with_remedy() -> None:
    preflight = _load()
    out = preflight.render(
        [
            preflight.Check("python", True, "3.13.4"),
            preflight.Check("kilo", False, "not found", "npm install -g @kilocode/cli"),
        ]
    )
    assert "[ok  ] python: 3.13.4" in out
    assert "[FAIL] kilo: not found" in out
    assert "fix: npm install -g @kilocode/cli" in out


def test_check_kilo_reports_missing_binary_with_remedy() -> None:
    preflight = _load()
    result = preflight.check_kilo("definitely-not-a-kilo-binary-9137")
    assert result.ok is False
    assert result.remedy
    assert "npm install" in result.remedy


def test_check_model_reports_missing_and_present_models(monkeypatch) -> None:
    preflight = _load()
    from aura.integrations.ollama_runtime import OllamaRuntimeManager

    monkeypatch.setattr(
        OllamaRuntimeManager,
        "list_models",
        lambda self: [{"name": "granite4.1:3b"}, {"name": "qwen2.5-coder:3b"}],
    )
    ok = preflight.check_model("granite4.1:3b")
    assert ok.ok is True
    assert ok.detail == "granite4.1:3b"
    missing = preflight.check_model("ollama/qwen9:missing")
    assert missing.ok is False
    assert "ollama pull qwen9:missing" in missing.remedy
    assert preflight.check_model("").ok is True


def test_run_checks_covers_every_section() -> None:
    preflight = _load()
    ok = preflight.Check("x", True, "fine")
    for name in (
        "check_python",
        "check_kilo",
        "check_ollama",
        "check_model",
        "check_dev_tools",
    ):
        setattr(preflight, name, lambda *a, _ok=ok, **k: _ok)
    names = [item.name for item in preflight.run_checks(model="m", base_url="http://x")]
    assert names == ["x", "x", "x", "x", "x"]
    assert len(preflight.run_checks()) == 5


def test_optional_dev_tool_warning_never_fails_the_run(monkeypatch, capsys) -> None:
    preflight = _load()
    results = [
        preflight.Check("python", True, "3.13.4"),
        preflight.Check("dev-tools", False, "missing: rg", "install ripgrep", optional=True),
    ]
    monkeypatch.setattr(preflight, "run_checks", lambda **kwargs: results)
    assert preflight.main([]) == 0
    out = capsys.readouterr().out
    assert "[warn] dev-tools: missing: rg" in out
    assert "fix: install ripgrep" in out
    assert "[FAIL]" not in out
    assert preflight.passed(results) is True


def test_dev_tools_check_lists_missing_and_found(monkeypatch) -> None:
    preflight = _load()
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/ruff" if name == "ruff" else None)
    result = preflight.check_dev_tools()
    assert result.optional is True
    assert result.ok is False
    assert result.detail.startswith("missing: rg, mypy")
    assert "found: ruff" in result.detail
    assert preflight.passed([result]) is True


def test_main_reports_json_and_exit_code(monkeypatch, capsys) -> None:
    preflight = _load()
    failing = [
        preflight.Check("python", True, "3.13.4"),
        preflight.Check("ollama", False, "not reachable", "Start Ollama"),
    ]
    monkeypatch.setattr(preflight, "run_checks", lambda **kwargs: failing)
    assert preflight.main(["--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["checks"][1]["remedy"] == "Start Ollama"

    monkeypatch.setattr(
        preflight, "run_checks", lambda **kwargs: [preflight.Check("python", True, "3.13.4")]
    )
    assert preflight.main(["--model", "granite4.1:3b"]) == 0
    assert "[ok  ] python: 3.13.4" in capsys.readouterr().out
