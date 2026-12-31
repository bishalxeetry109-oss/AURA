"""Project Kilo config stays on Kilo-native tools only (no manual MCP pack)."""
from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _project_kilo_config() -> dict:
    return json.loads((REPO_ROOT / ".kilocode" / "kilo.json").read_text(encoding="utf-8"))


def test_no_manual_mcp_pack_in_project_config():
    config = _project_kilo_config()
    mcp = config.get("mcp") or {}
    assert "context7" not in mcp
    assert "playwright" not in mcp
    assert "kali-ide-context" not in mcp


def test_permission_pack_keeps_tool_gates_without_mcp_leftovers():
    permission = _project_kilo_config()["permission"]
    assert permission["task"] == "deny"
    assert "context7_*" not in permission
    assert "playwright_*" not in permission


def test_single_resident_model_for_main_and_small():
    config = _project_kilo_config()
    model = config["model"]
    assert model == config["small_model"]
    assert model.startswith("ollama/")
    model_id = model.removeprefix("ollama/")
    registered = config["provider"]["ollama"]["models"]
    assert model_id in registered
