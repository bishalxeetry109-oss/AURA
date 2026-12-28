"""Persisted local-model capability/validation results.

This stores only local test outcomes (smoke/tool-call/ACP verification). It
never infers capability from model names or marketing metadata.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aura.core.config import data_dir

CAP_UNKNOWN = "UNKNOWN"
CAP_TEXT_VERIFIED = "TEXT_VERIFIED"
CAP_TOOL_CALL_VERIFIED = "TOOL_CALL_VERIFIED"
CAP_TOOL_SELECTION_UNRELIABLE = "TOOL_SELECTION_UNRELIABLE"
CAP_TOOL_CALL_UNSUPPORTED = "TOOL_CALL_UNSUPPORTED"
CAP_VERIFICATION_FAILED = "VERIFICATION_FAILED"
CAPABILITY_STATES = (
    CAP_UNKNOWN,
    CAP_TEXT_VERIFIED,
    CAP_TOOL_CALL_VERIFIED,
    CAP_TOOL_SELECTION_UNRELIABLE,
    CAP_TOOL_CALL_UNSUPPORTED,
    CAP_VERIFICATION_FAILED,
)

SCHEMA_VERSION = 2
_HISTORY_LIMIT = 20


@dataclass
class ModelCapabilityRecord:
    model: str
    provider: str = ""
    smoke_ok: bool | None = None
    smoke_detail: str = ""
    tool_call_ok: bool | None = None
    tool_call_detail: str = ""
    probe_passed: int | None = None
    probe_detail: str = ""
    streaming_ok: bool | None = None
    structured_output_ok: bool | None = None
    acp_selectable_ok: bool | None = None
    acp_plain_text_ok: bool | None = None
    acp_tool_event_ok: bool | None = None
    acp_readonly_tool_ok: bool | None = None
    acp_repeated_single_ok: bool | None = None
    acp_multi_tool_ok: bool | None = None
    acp_custom_tools_ok: bool | None = None
    acp_custom_tool_permissions_ok: bool | None = None
    acp_coding_analysis_ok: bool | None = None
    acp_secret_file_denied_ok: bool | None = None
    acp_outside_workspace_denied_ok: bool | None = None
    acp_write_denied_ok: bool | None = None
    acp_cancellation_ok: bool | None = None
    write_edit_ok: bool | None = None
    last_tested_at: str = ""
    notes: str = ""
    # Verified capability intelligence (added in schema v2).
    model_digest: str = ""
    capability_state: str = ""
    text_generation_ok: bool | None = None
    tool_selection_ok: bool | None = None
    tool_selection_detail: str = ""
    tool_execution_ok: bool | None = None
    tool_result_ok: bool | None = None
    final_response_ok: bool | None = None
    repeated_tool_ok: bool | None = None
    mcp_compatible: bool | None = None
    failure_reason: str = ""
    last_verified_at: str = ""
    runtime_info: dict[str, Any] = field(default_factory=dict)
    verification_history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_capability_state(record: ModelCapabilityRecord | None) -> str:
    """Return the explicit capability state, falling back to legacy flags."""
    if record is None:
        return CAP_UNKNOWN
    raw = str(getattr(record, "capability_state", "") or "").strip().upper()
    if raw in CAPABILITY_STATES:
        return raw
    if getattr(record, "acp_readonly_tool_ok", None) is True:
        return CAP_TOOL_CALL_VERIFIED
    if getattr(record, "tool_call_ok", None) is True:
        if getattr(record, "tool_selection_ok", None) is False:
            return CAP_TOOL_SELECTION_UNRELIABLE
        return CAP_TOOL_CALL_VERIFIED
    if (
        getattr(record, "acp_tool_event_ok", None) is False
        or getattr(record, "acp_readonly_tool_ok", None) is False
        or getattr(record, "tool_call_ok", None) is False
    ):
        return CAP_TOOL_CALL_UNSUPPORTED
    if (
        getattr(record, "smoke_ok", None) is True
        or getattr(record, "streaming_ok", None) is True
        or getattr(record, "acp_plain_text_ok", None) is True
    ):
        return CAP_TEXT_VERIFIED
    return CAP_UNKNOWN


def is_tool_verified(record: ModelCapabilityRecord | None) -> bool:
    return resolve_capability_state(record) == CAP_TOOL_CALL_VERIFIED


def capability_evidence_current(
    record: ModelCapabilityRecord | None, current_digest: str
) -> bool:
    """Return False when a stored record belongs to a different model version."""
    if record is None:
        return False
    stored = str(record.model_digest or "").strip()
    current = str(current_digest or "").strip()
    if stored and current:
        return stored == current
    return True


class ModelCapabilityStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir() / "model_capabilities.json")

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": SCHEMA_VERSION, "models": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"schema_version": SCHEMA_VERSION, "models": {}}
        if not isinstance(data, dict):
            return {"schema_version": SCHEMA_VERSION, "models": {}}
        models = data.get("models")
        if not isinstance(models, dict):
            data["models"] = {}
        data.setdefault("schema_version", 1)
        return data

    def _save(self, data: dict[str, Any]) -> None:
        data["schema_version"] = SCHEMA_VERSION
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def get(self, model: str, provider: str = "") -> ModelCapabilityRecord:
        data = self._load()
        key = self._key(model, provider)
        raw = data["models"].get(key)
        if not isinstance(raw, dict):
            # fallback: any provider entry for same model
            for _key, v in data["models"].items():
                if isinstance(v, dict) and v.get("model") == model:
                    raw = v
                    break
        if not isinstance(raw, dict):
            return ModelCapabilityRecord(model=model, provider=provider, capability_state=CAP_UNKNOWN)
        record = self._record_from_raw(raw, model, provider)
        record.capability_state = resolve_capability_state(record)
        return record

    def update(self, model: str, provider: str = "", **fields: Any) -> ModelCapabilityRecord:
        data = self._load()
        key = self._key(model, provider)
        current = data["models"].get(key)
        if not isinstance(current, dict):
            current = {"model": model, "provider": provider}
        known = set(ModelCapabilityRecord.__dataclass_fields__)
        for field_name, value in fields.items():
            if field_name in known and field_name != "verification_history":
                current[field_name] = value
        current["model"] = model
        current["provider"] = provider
        data["models"][key] = current
        self._save(data)
        return self.get(model, provider)

    def record_verification(
        self,
        model: str,
        provider: str = "",
        *,
        state: str,
        **fields: Any,
    ) -> ModelCapabilityRecord:
        """Persist a verified outcome and append a bounded history entry."""
        if state not in CAPABILITY_STATES:
            raise ValueError(f"Unknown capability state: {state!r}")
        stamp = str(fields.pop("last_verified_at", "") or "") or time.strftime("%Y-%m-%d %H:%M:%S")
        payload = dict(fields)
        payload["capability_state"] = state
        payload["last_verified_at"] = stamp
        payload.setdefault("last_tested_at", stamp)
        if state == CAP_TOOL_CALL_VERIFIED:
            payload.setdefault("tool_call_ok", True)
            payload.setdefault("tool_selection_ok", True)
            payload.setdefault("mcp_compatible", True)
        elif state == CAP_TOOL_SELECTION_UNRELIABLE:
            payload.setdefault("tool_call_ok", True)
            payload.setdefault("tool_selection_ok", False)
        elif state == CAP_TOOL_CALL_UNSUPPORTED:
            payload.setdefault("tool_call_ok", False)
        elif state == CAP_TEXT_VERIFIED:
            payload.setdefault("text_generation_ok", True)
            payload.setdefault("smoke_ok", True)
        self.update(model, provider, **payload)
        data = self._load()
        key = self._key(model, provider)
        entry = data["models"].get(key)
        if isinstance(entry, dict):
            history = entry.get("verification_history")
            if not isinstance(history, list):
                history = []
            history.append(self._history_entry(payload, stamp))
            entry["verification_history"] = history[-_HISTORY_LIMIT:]
            self._save(data)
        return self.get(model, provider)

    @staticmethod
    def _history_entry(payload: dict[str, Any], stamp: str) -> dict[str, Any]:
        keep = (
            "capability_state",
            "model_digest",
            "text_generation_ok",
            "smoke_ok",
            "tool_call_ok",
            "tool_selection_ok",
            "tool_selection_detail",
            "tool_execution_ok",
            "tool_result_ok",
            "final_response_ok",
            "repeated_tool_ok",
            "mcp_compatible",
            "failure_reason",
        )
        entry: dict[str, Any] = {"at": stamp}
        for key in keep:
            if key in payload:
                entry[key] = payload[key]
        runtime = payload.get("runtime_info")
        if isinstance(runtime, dict) and runtime:
            entry["runtime_info"] = dict(runtime)
        return entry

    @staticmethod
    def _record_from_raw(raw: dict[str, Any], model: str, provider: str) -> ModelCapabilityRecord:
        history = raw.get("verification_history")
        if not isinstance(history, list):
            history = []
        runtime = raw.get("runtime_info")
        if not isinstance(runtime, dict):
            runtime = {}

        def _bool(key: str) -> bool | None:
            value = raw.get(key)
            return value if isinstance(value, bool) else None

        def _text(key: str, default: str = "") -> str:
            value = raw.get(key)
            return str(value) if value is not None else default

        def _int(key: str) -> int | None:
            value = raw.get(key)
            return value if isinstance(value, int) and not isinstance(value, bool) else None

        return ModelCapabilityRecord(
            model=str(raw.get("model") or model),
            provider=str(raw.get("provider") or provider),
            smoke_ok=_bool("smoke_ok"),
            smoke_detail=_text("smoke_detail"),
            tool_call_ok=_bool("tool_call_ok"),
            tool_call_detail=_text("tool_call_detail"),
            probe_passed=_int("probe_passed"),
            probe_detail=_text("probe_detail"),
            streaming_ok=_bool("streaming_ok"),
            structured_output_ok=_bool("structured_output_ok"),
            acp_selectable_ok=_bool("acp_selectable_ok"),
            acp_plain_text_ok=_bool("acp_plain_text_ok"),
            acp_tool_event_ok=_bool("acp_tool_event_ok"),
            acp_readonly_tool_ok=_bool("acp_readonly_tool_ok"),
            acp_repeated_single_ok=_bool("acp_repeated_single_ok"),
            acp_multi_tool_ok=_bool("acp_multi_tool_ok"),
            acp_custom_tools_ok=_bool("acp_custom_tools_ok"),
            acp_custom_tool_permissions_ok=_bool("acp_custom_tool_permissions_ok"),
            acp_coding_analysis_ok=_bool("acp_coding_analysis_ok"),
            acp_secret_file_denied_ok=_bool("acp_secret_file_denied_ok"),
            acp_outside_workspace_denied_ok=_bool("acp_outside_workspace_denied_ok"),
            acp_write_denied_ok=_bool("acp_write_denied_ok"),
            acp_cancellation_ok=_bool("acp_cancellation_ok"),
            write_edit_ok=_bool("write_edit_ok"),
            last_tested_at=_text("last_tested_at"),
            notes=_text("notes"),
            model_digest=_text("model_digest"),
            capability_state=_text("capability_state"),
            text_generation_ok=_bool("text_generation_ok"),
            tool_selection_ok=_bool("tool_selection_ok"),
            tool_selection_detail=_text("tool_selection_detail"),
            tool_execution_ok=_bool("tool_execution_ok"),
            tool_result_ok=_bool("tool_result_ok"),
            final_response_ok=_bool("final_response_ok"),
            repeated_tool_ok=_bool("repeated_tool_ok"),
            mcp_compatible=_bool("mcp_compatible"),
            failure_reason=_text("failure_reason"),
            last_verified_at=_text("last_verified_at"),
            runtime_info=dict(runtime),
            verification_history=history[-_HISTORY_LIMIT:],
        )

    @staticmethod
    def _key(model: str, provider: str = "") -> str:
        p = (provider or "any").strip().lower()
        m = (model or "").strip()
        return f"{p}::{m}"
