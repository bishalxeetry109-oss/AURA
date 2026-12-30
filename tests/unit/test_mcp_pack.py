"""Phase 6 MCP pack in the project Kilo config (context7 on, playwright gated)."""
from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _project_kilo_config() -> dict:
    return json.loads((REPO_ROOT / ".kilocode" / "kilo.json").read_text(encoding="utf-8"))


def test_mcp_pack_context7_and_playwright_disabled():
    mcp = _project_kilo_config()["mcp"]
    assert mcp["context7"]["enabled"] is False
    assert "@upstash/context7-mcp@latest" in mcp["context7"]["command"]
    assert mcp["playwright"]["enabled"] is False
    assert "@playwright/mcp@latest" in mcp["playwright"]["command"]
    # kali-ide-context stays Aura-session-injected only (no duplicate source).
    assert "kali-ide-context" not in mcp


def test_permission_pack_delegation_and_docs_tools():
    permission = _project_kilo_config()["permission"]
    assert permission["task"] == "allow"
    assert permission["context7_*"] == "allow"
    assert permission["playwright_*"] == "ask"


def test_single_resident_model_for_main_and_small():
    config = _project_kilo_config()
    model = config["model"]
    assert model == config["small_model"]
    assert model.startswith("ollama/")
    model_id = model.removeprefix("ollama/")
    registered = config["provider"]["ollama"]["models"]
    assert model_id in registered
