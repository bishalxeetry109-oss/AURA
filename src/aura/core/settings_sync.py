"""Portable settings sync: export and import ``AppConfig`` without secrets."""
from __future__ import annotations

import json
from typing import Any

from aura.core.config import AppConfig

# Local history is per-machine; never carried in a portable settings file.
_LOCAL_ONLY_KEYS = ("recent_workspaces", "recent_files", "last_workspace", "explicit_keys")


def export_payload(config: AppConfig) -> str:
    """Serialise the config to JSON, stripping API keys and local history."""
    data = config.model_dump(mode="json")
    ai = data.get("ai")
    if isinstance(ai, dict):
        ai.pop("api_key", None)
    for key in _LOCAL_ONLY_KEYS:
        data.pop(key, None)
    return json.dumps(data, indent=2, sort_keys=True)


def merge_imported(current: AppConfig, payload: str | dict[str, Any]) -> AppConfig:
    """Validate a portable payload and merge it, keeping local secrets/history."""
    if isinstance(payload, str):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Settings file is not valid JSON: {exc}") from exc
    else:
        data = dict(payload)
    if not isinstance(data, dict):
        raise ValueError("Settings file must contain a JSON object")
    try:
        imported = AppConfig.model_validate(data)
    except Exception as exc:
        raise ValueError(f"Settings file is not compatible: {exc}") from exc
    merged = imported.model_copy(deep=True)
    merged.ai.api_key = current.ai.api_key
    merged.recent_workspaces = list(current.recent_workspaces)
    merged.recent_files = list(current.recent_files)
    merged.last_workspace = current.last_workspace
    merged.explicit_keys = list(current.explicit_keys)
    return merged


def apply_merged(target: AppConfig, merged: AppConfig) -> None:
    """Copy every field of ``merged`` onto ``target`` in place."""
    for name in AppConfig.model_fields:
        setattr(target, name, getattr(merged, name))
