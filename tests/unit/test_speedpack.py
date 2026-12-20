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
    assert MANAGED_OLLAMA_ENV["OLLAMA_MAX_LOADED_MODELS"] == "2"
    assert MANAGED_OLLAMA_ENV["OLLAMA_KEEP_ALIVE"] == "1h"
    assert MANAGED_OLLAMA_ENV["OLLAMA_NUM_PARALLEL"] == "2"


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
