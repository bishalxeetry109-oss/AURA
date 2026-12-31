"""Native Kilo permission config written by KALI."""
from __future__ import annotations

import json
from pathlib import Path

from aura.integrations.kilo_config import KiloConfigManager


def test_native_permissions_default_to_ask(tmp_path: Path) -> None:
    path = tmp_path / "kilo.json"
    manager = KiloConfigManager(path)
    manager.save({"model": "ollama/qwen2.5-coder:3b"})
    change = manager.ensure_native_permissions()
    assert change.changed is True
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["permission"] == {"edit": "ask", "write": "ask", "bash": "ask"}

    again = manager.ensure_native_permissions()
    assert again.changed is False


def test_native_permissions_preserve_explicit_values(tmp_path: Path) -> None:
    path = tmp_path / "kilo.json"
    manager = KiloConfigManager(path)
    manager.save({"permission": {"edit": "allow", "task": "allow"}})
    manager.ensure_native_permissions()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["permission"]["edit"] == "allow"
    assert data["permission"]["task"] == "allow"
    assert data["permission"]["write"] == "ask"
    assert data["permission"]["bash"] == "ask"
