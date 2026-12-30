import json

import pytest

from aura.core.config import AppConfig
from aura.core.settings_sync import apply_merged, export_payload, merge_imported


def test_export_strips_secrets_and_local_history() -> None:
    cfg = AppConfig()
    cfg.ai.api_key = "sk-secret"
    cfg.recent_workspaces = ["C:/work/one"]
    cfg.recent_files = ["C:/work/one/a.py"]
    cfg.last_workspace = "C:/work/one"
    data = json.loads(export_payload(cfg))
    assert "api_key" not in data["ai"]
    assert "recent_workspaces" not in data
    assert "recent_files" not in data
    assert "last_workspace" not in data
    assert "sk-secret" not in json.dumps(data)


def test_import_round_trip_applies_portable_settings_only() -> None:
    source = AppConfig()
    source.theme = "light"
    source.sidebar.position = "right"
    source.sidebar.panel_position = "right"
    source.editor.font_size = 15
    source.editor.word_wrap = True

    target = AppConfig()
    target.ai.api_key = "local-secret"
    target.recent_workspaces = ["C:/kept"]

    merged = merge_imported(target, export_payload(source))
    assert merged.theme == "light"
    assert merged.sidebar.position == "right"
    assert merged.sidebar.panel_position == "right"
    assert merged.editor.font_size == 15
    assert merged.editor.word_wrap is True
    assert merged.ai.api_key == "local-secret"
    assert merged.recent_workspaces == ["C:/kept"]

    apply_merged(target, merged)
    assert target.theme == "light"
    assert target.ai.api_key == "local-secret"


def test_import_rejects_bad_payloads() -> None:
    cfg = AppConfig()
    with pytest.raises(ValueError):
        merge_imported(cfg, "{not json")
    with pytest.raises(ValueError):
        merge_imported(cfg, "[]")
    with pytest.raises(ValueError):
        merge_imported(cfg, {"theme": 123, "window": "not-a-dict"})
