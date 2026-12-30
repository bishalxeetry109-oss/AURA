"""Phase 1 speed pack: Ollama env, per-tier num_ctx, small_model, targeted tests."""
from __future__ import annotations

from aura.ai.model_catalog import CATALOG, default_context_for
from aura.core.config import AISettings
from aura.core.targeted_tests import derive_targeted_tests, targeted_pytest_command
from aura.integrations.kilo_config import KiloConfigManager
from aura.integrations.ollama_runtime import MANAGED_OLLAMA_ENV


def test_managed_ollama_env_speed_flags():
    assert MANAGED_OLLAMA_ENV["OLLAMA_FLASH_ATTENTION"] == "1"
    assert MANAGED_OLLAMA_ENV["OLLAMA_KV_CACHE_TYPE"] == "q8_0"
    assert MANAGED_OLLAMA_ENV["OLLAMA_MAX_LOADED_MODELS"] == "1"
    assert MANAGED_OLLAMA_ENV["OLLAMA_KEEP_ALIVE"] == "1h"
    assert MANAGED_OLLAMA_ENV["OLLAMA_NUM_PARALLEL"] == "1"
    assert MANAGED_OLLAMA_ENV["OLLAMA_CONTEXT_LENGTH"] == "8192"


def test_default_context_for_tiers():
    assert default_context_for("qwen2.5-coder:1.5b") == 8192
    assert default_context_for("qwen2.5-coder:3b") == 16384
    assert default_context_for("ollama/qwen2.5-coder:7b") == 16384
    assert default_context_for("nomic-embed-text") == 8192
    assert default_context_for("some-model:14b") == 32768
    assert default_context_for("some-model:4b") == 16384


def test_catalog_profiles_intact_and_tiered():
    by_id = {p.id: p for p in CATALOG}
    assert by_id["qwen2.5-coder:1.5b"].context_length == 8192
    assert by_id["qwen2.5-coder:3b"].context_length == 16384
    assert by_id["qwen2.5-coder:7b"].context_length == 16384
    # 14B profile fields must survive (regression guard).
    assert by_id["qwen2.5-coder:14b"].output_limit == 8192
    assert by_id["qwen2.5-coder:14b"].intended_use.startswith("Strong mid-size")


def test_ai_settings_default_context_is_cpu_sized():
    assert AISettings().ollama_context_tokens == 16384


def test_ensure_local_ollama_sets_small_model(tmp_path):
    path = tmp_path / "kilo.json"
    mgr = KiloConfigManager(path)
    change = mgr.ensure_local_ollama(
        model="qwen2.5-coder:3b",
        context=default_context_for("qwen2.5-coder:3b"),
        output=8192,
        tool_call=True,
        small_model="qwen2.5-coder:3b",
    )
    assert change.changed
    data = mgr.load()
    assert data["model"] == "ollama/qwen2.5-coder:3b"
    assert data["small_model"] == "ollama/qwen2.5-coder:3b"
    assert data["provider"]["ollama"]["models"]["qwen2.5-coder:3b"]["limit"]["context"] == 16384


def _touch(root, rel):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# fixture\n", encoding="utf-8")


def test_derive_targeted_tests_maps_source_and_tests(tmp_path):
    _touch(tmp_path, "tests/unit/test_foo.py")
    _touch(tmp_path, "tests/ui/test_foo.py")
    _touch(tmp_path, "tests/unit/test_bar.py")

    changed = [
        "src/aura/core/foo.py",
        "tests/unit/test_bar.py",
        "src/aura/core/foo.py",  # duplicate -> deduped
        "README.md",  # non-python -> ignored
        ".pytest_cache/x.py",  # ignored dir
    ]
    assert derive_targeted_tests(changed, tmp_path) == [
        "tests/unit/test_foo.py",
        "tests/ui/test_foo.py",
        "tests/unit/test_bar.py",
    ]


def test_targeted_verify_command_handles_js_tests_and_npm_script(tmp_path):
    from aura.core.targeted_tests import targeted_verify_command

    (tmp_path / "package.json").write_text('{"scripts": {"test": "vitest run"}}', encoding="utf-8")
    _touch(tmp_path, "src/foo.ts")
    _touch(tmp_path, "src/foo.test.ts")
    command, targets, label = targeted_verify_command(["src/foo.ts"], tmp_path)
    assert command == "npm test --silent -- src/foo.test.ts"
    assert targets == ["src/foo.test.ts"]
    assert label == "npm test"

    command, targets, label = targeted_verify_command(["src/other.ts"], tmp_path)
    assert command == "npm test --silent"
    assert targets == []
    assert label == "npm test"


def test_targeted_verify_command_ignores_js_without_test_script(tmp_path):
    from aura.core.targeted_tests import targeted_verify_command

    _touch(tmp_path, "src/foo.ts")
    (tmp_path / "package.json").write_text('{"scripts": {}}', encoding="utf-8")
    assert targeted_verify_command(["src/foo.ts"], tmp_path) == ("", [], "")


def test_targeted_verify_commands_runs_python_and_js_for_mixed_changes(tmp_path):
    from aura.core.targeted_tests import targeted_verify_commands

    (tmp_path / "package.json").write_text(
        '{"scripts": {"test": "vitest run"}}', encoding="utf-8"
    )
    _touch(tmp_path, "tests/unit/test_foo.py")
    _touch(tmp_path, "src/foo.ts")
    _touch(tmp_path, "src/foo.test.ts")

    steps = targeted_verify_commands(["src/foo.py", "src/foo.ts"], tmp_path)

    assert [step[2] for step in steps] == ["pytest", "npm test"]
    assert steps[0][0] == "python -m pytest -q tests/unit/test_foo.py"
    assert steps[1][0] == "npm test --silent -- src/foo.test.ts"


def test_targeted_verify_commands_adds_rust_and_go_checks(tmp_path, monkeypatch):
    from aura.core.targeted_tests import targeted_verify_commands

    (tmp_path / "Cargo.toml").write_text('[package]\nname = "demo"\n', encoding="utf-8")
    (tmp_path / "go.mod").write_text("module demo\n", encoding="utf-8")
    _touch(tmp_path, "src/main.rs")
    _touch(tmp_path, "cmd/main.go")
    monkeypatch.setattr("shutil.which", lambda name: name if name in {"cargo", "go"} else None)

    steps = targeted_verify_commands(["src/main.rs", "cmd/main.go"], tmp_path)

    assert [step[2] for step in steps] == ["cargo test", "go test"]
    assert steps[0][:2] == ("cargo test", [])
    assert steps[1][:2] == ("go test ./...", [])


def test_derive_targeted_tests_fallback_and_command(tmp_path):
    _touch(tmp_path, "tests/unit/test_foo.py")
    # No matching test file on disk -> nothing emitted (no phantom pytest target).
    assert derive_targeted_tests(["src/aura/core/missing.py"], tmp_path) == []
    assert targeted_pytest_command([], tmp_path) == "python -m pytest -q"
    assert targeted_pytest_command(["docs/x.md"], tmp_path) == "python -m pytest -q"
    assert targeted_pytest_command(["src/aura/core/foo.py"], tmp_path) == (
        "python -m pytest -q tests/unit/test_foo.py"
    )
    # No root: conventional unit path without existence checks.
    assert derive_targeted_tests(["src/aura/foo.py"]) == ["tests/unit/test_foo.py"]
