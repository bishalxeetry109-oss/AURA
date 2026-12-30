from __future__ import annotations

import json
from pathlib import Path

from aura.integrations.kilo_config import KiloConfigManager, default_global_config_path


def test_default_global_config_prefers_existing_jsonc(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    cfg_dir = home / ".config" / "kilo"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "kilo.jsonc").write_text("{/* comment */}\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    p = default_global_config_path()
    assert p.name == "kilo.jsonc"


def test_jsonc_sidecar_write_preserves_original(tmp_path: Path) -> None:
    jsonc = tmp_path / "kilo.jsonc"
    jsonc.write_text('{"theme":"dark","provider":{"openai":{"apiKey":"x"}}}\n', encoding="utf-8")
    mgr = KiloConfigManager(jsonc)
    change = mgr.ensure_local_ollama(
        model="qwen2.5-coder:7b",
        allow_sidecar_for_jsonc=True,
    )
    assert change.changed is True
    assert change.path.name == "kilo.json"
    assert change.path.exists()
    # original JSONC untouched
    assert jsonc.read_text(encoding="utf-8").startswith('{"theme"')
    data = json.loads(change.path.read_text(encoding="utf-8"))
    assert data["provider"]["openai"]["apiKey"] == "x"
    assert data["provider"]["ollama"]["options"]["baseURL"].endswith("/v1")
    assert data["model"] == "ollama/qwen2.5-coder:7b"


def test_ensure_local_ollama_writes_options_baseurl_that_kilo_reads(tmp_path: Path) -> None:
    # Kilo ACP reads provider.ollama.options.baseURL; a flat baseURL is ignored
    # and makes every prompt fail with "Internal error: Invalid URL".
    cfg = tmp_path / "kilo.json"
    mgr = KiloConfigManager(cfg)
    change = mgr.ensure_local_ollama(
        model="qwen2.5-coder:3b",
        base_url="http://127.0.0.1:11434/v1",
        context=8192,
        output=2048,
        tool_call=True,
    )
    assert change.changed is True
    raw = json.loads(cfg.read_text(encoding="utf-8"))
    # Flat key must NOT be written; nested options.baseURL must be.
    assert "baseURL" not in raw["provider"]["ollama"]
    assert raw["provider"]["ollama"]["options"]["baseURL"] == "http://127.0.0.1:11434/v1"
    assert raw["model"] == "ollama/qwen2.5-coder:3b"

    # The inspector reads the nested key back.
    state = mgr.inspect_local_ollama()
    assert state["base_url"] == "http://127.0.0.1:11434/v1"
    assert state["has_ollama_provider"] is True

    # Second identical write is idempotent.
    change2 = mgr.ensure_local_ollama(
        model="qwen2.5-coder:3b",
        base_url="http://127.0.0.1:11434/v1",
        context=8192,
        output=2048,
        tool_call=True,
    )
    assert change2.changed is False


def test_ensure_tool_output_limits_bounds_defaults_and_keeps_tighter_values(
    tmp_path: Path,
) -> None:
    cfg = tmp_path / "kilo.json"
    mgr = KiloConfigManager(cfg)
    change = mgr.ensure_tool_output_limits()
    assert change.changed is True
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["tool_output"] == {"max_lines": 200, "max_bytes": 12000}
    assert mgr.ensure_tool_output_limits().changed is False

    data["tool_output"] = {"max_lines": 80, "max_bytes": 4000}
    cfg.write_text(json.dumps(data), encoding="utf-8")
    assert mgr.ensure_tool_output_limits().changed is False
    preserved = json.loads(cfg.read_text(encoding="utf-8"))
    assert preserved["tool_output"] == {"max_lines": 80, "max_bytes": 4000}
