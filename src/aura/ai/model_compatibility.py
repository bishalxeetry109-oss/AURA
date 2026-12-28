"""Model compatibility layer for local Ollama models used by the Kilo agent.

Capabilities are derived from real metadata (``/api/show``) and verified
probe results, never from a model's name alone. A model is only reported as
tool-capable when a recorded tool-call probe succeeded.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from aura.ai.model_capabilities import (
    CAP_TEXT_VERIFIED,
    CAP_TOOL_CALL_UNSUPPORTED,
    CAP_TOOL_CALL_VERIFIED,
    CAP_TOOL_SELECTION_UNRELIABLE,
    CAP_UNKNOWN,
    CAP_VERIFICATION_FAILED,
    ModelCapabilityStore,
    resolve_capability_state,
)
from aura.ai.model_catalog import CATALOG, fits_hardware
from aura.core.hardware import HardwareSnapshot

ShowFn = Callable[[str], dict[str, Any]]

_PARAM_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([bm])\b", re.IGNORECASE)
_CODE_FAMILY_HINTS = ("coder", "code", "starcoder", "codellama", "deepseek-coder", "devstral")
_LONG_AGENT_MIN_CONTEXT = 8192

CAPABILITY_CHAT = "chat"
CAPABILITY_CODE_COMPLETION = "code_completion"
CAPABILITY_TOOL_CALLING = "tool_calling"
CAPABILITY_LONG_AGENT = "long_agent"

STATE_NOT_TESTED = "NOT_TESTED"
STATE_PASS = "PASS"
STATE_FAIL = "FAIL"
STATE_TIMEOUT = "TIMEOUT"
STATE_UNSUPPORTED = "UNSUPPORTED"
STATE_ERROR = "ERROR"
VALID_STATES = {
    STATE_NOT_TESTED,
    STATE_PASS,
    STATE_FAIL,
    STATE_TIMEOUT,
    STATE_UNSUPPORTED,
    STATE_ERROR,
}


def state_from_flag(value: bool | None) -> str:
    if value is True:
        return STATE_PASS
    if value is False:
        return STATE_FAIL
    return STATE_NOT_TESTED


@dataclass
class ModelCompatibilityProfile:
    model: str
    installed: bool = True
    installed_status: str = STATE_NOT_TESTED
    loaded_status: str = STATE_NOT_TESTED
    direct_text_status: str = STATE_NOT_TESTED
    direct_tool_status: str = STATE_NOT_TESTED
    direct_streaming_tool_status: str = STATE_NOT_TESTED
    acp_selectable_status: str = STATE_NOT_TESTED
    acp_plain_text_status: str = STATE_NOT_TESTED
    acp_tool_event_status: str = STATE_NOT_TESTED
    acp_readonly_tool_status: str = STATE_NOT_TESTED
    acp_repeated_single_status: str = STATE_NOT_TESTED
    acp_multi_tool_status: str = STATE_NOT_TESTED
    acp_custom_tools_status: str = STATE_NOT_TESTED
    acp_custom_tool_permissions_status: str = STATE_NOT_TESTED
    acp_coding_analysis_status: str = STATE_NOT_TESTED
    acp_secret_file_denied_status: str = STATE_NOT_TESTED
    acp_outside_workspace_denied_status: str = STATE_NOT_TESTED
    acp_write_denied_status: str = STATE_NOT_TESTED
    acp_cancellation_status: str = STATE_NOT_TESTED
    write_edit_status: str = STATE_NOT_TESTED
    context_budget: int | None = None
    first_token_seconds: float | None = None
    total_response_seconds: float | None = None
    memory_usage_mb: float | None = None
    last_verified_at: str = ""
    loaded_in_ollama: bool | None = None
    acp_advertised: bool | None = None
    session_selectable: bool | None = None
    metadata_tool_capable: bool | None = None
    readonly_tool_task_verified: bool | None = None
    acp_agent_verified: bool | None = None
    family: str = ""
    quantization: str = ""
    parameter_size: str = ""
    parameter_billions: float | None = None
    context_length: int | None = None
    size_bytes: int = 0
    memory_estimate_gb: float | None = None
    ram_suitable: bool | None = None
    streaming_supported: bool | None = None
    structured_output_ok: bool | None = None
    tool_call_verified: bool | None = None
    capability_state: str = CAP_UNKNOWN
    tool_selection_ok: bool | None = None
    mcp_compatible: bool | None = None
    failure_reason: str = ""
    model_digest: str = ""
    categories: list[str] = field(default_factory=list)
    suitable_for_agent: bool | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def tool_capable(self) -> bool | None:
        return self.tool_call_verified

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def summary(self) -> str:
        verified = {True: "verified", False: "failed", None: "untested"}[self.tool_call_verified]
        roles = ", ".join(self.categories) or "unknown"
        state = (
            f"installed={self.installed_status}, direct_text={self.direct_text_status}, "
            f"direct_tool={self.direct_tool_status}, "
            f"direct_stream_tool={self.direct_streaming_tool_status}, "
            f"acp_selectable={self.acp_selectable_status}, "
            f"acp_text={self.acp_plain_text_status}, acp_tool_event={self.acp_tool_event_status}, "
            f"readonly_tool={self.acp_readonly_tool_status}, "
            f"repeated_single={self.acp_repeated_single_status}, "
            f"multi_tool={self.acp_multi_tool_status}, "
            f"custom_tools={self.acp_custom_tools_status}, "
            f"custom_tool_permissions={self.acp_custom_tool_permissions_status}, "
            f"coding_analysis={self.acp_coding_analysis_status}, "
            f"write_edit={self.write_edit_status}, "
            f"acp_agent_verified={self.acp_agent_verified}"
        )
        return (
            f"{self.model} ({self.parameter_size or 'unknown size'}, "
            f"{self.quantization or 'unknown quant'}, ctx {self.context_length or '?'}): "
            f"tool-calling {verified}; {state}; roles: {roles}"
        )


def parse_parameter_billions(text: str) -> float | None:
    match = _PARAM_SIZE_RE.search(str(text or ""))
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).lower()
    return value / 1000.0 if unit == "m" else value


def _metadata_from_show(show: dict[str, Any]) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    details = show.get("details") if isinstance(show, dict) else None
    if isinstance(details, dict):
        meta["family"] = str(details.get("family") or "")
        meta["quantization"] = str(details.get("quantization_level") or "")
        meta["parameter_size"] = str(details.get("parameter_size") or "")
    model_info = show.get("model_info") if isinstance(show, dict) else None
    if isinstance(model_info, dict):
        for key, value in model_info.items():
            if key.endswith(".context_length") and isinstance(value, int):
                meta["context_length"] = value
                break
    return meta


def _catalog_profile(model: str):
    clean = model.lower().removeprefix("ollama/")
    return next((p for p in CATALOG if p.id == clean), None)


def _memory_estimate(model: str, size_bytes: int, parameter_billions: float | None, quantization: str) -> float | None:
    profile = _catalog_profile(model)
    if profile is not None:
        return float(profile.estimated_memory_gb)
    if size_bytes > 0:
        # Ollama reports the on-disk blob size; resident memory is close to it
        # plus a small KV-cache allowance.
        return round(size_bytes / (1024**3) * 1.1, 2)
    if parameter_billions:
        per_billion = 0.62  # q4_k_m default when quantization is unknown
        quant = quantization.lower()
        if quant:
            for key, value in (
                ("q2", 0.36),
                ("q3", 0.49),
                ("q4", 0.62),
                ("q5", 0.75),
                ("q6", 0.87),
                ("q8", 1.06),
                ("fp16", 2.0),
            ):
                if quant.startswith(key):
                    per_billion = value
                    break
        return round(parameter_billions * per_billion, 2)
    return None


def refresh_agent_suitability(profile: ModelCompatibilityProfile) -> None:
    """Keep ACP evidence separate from direct-Ollama tool-calling evidence."""
    state = str(profile.capability_state or CAP_UNKNOWN)
    if profile.acp_readonly_tool_status == STATE_PASS:
        profile.acp_agent_verified = True
    elif profile.acp_readonly_tool_status == STATE_FAIL:
        profile.acp_agent_verified = False
    elif profile.acp_tool_event_status == STATE_FAIL:
        profile.acp_agent_verified = False
    elif profile.acp_tool_event_status in {STATE_TIMEOUT, STATE_ERROR, STATE_UNSUPPORTED}:
        profile.acp_agent_verified = None
    if profile.acp_agent_verified is True and profile.ram_suitable is not False:
        profile.suitable_for_agent = True
    elif profile.acp_agent_verified is False or profile.ram_suitable is False:
        profile.suitable_for_agent = False
    elif profile.acp_tool_event_status in {STATE_TIMEOUT, STATE_ERROR, STATE_UNSUPPORTED}:
        profile.suitable_for_agent = None
    elif profile.tool_call_verified is True and profile.ram_suitable is not False:
        profile.suitable_for_agent = True
    elif profile.tool_call_verified is False:
        profile.suitable_for_agent = False
    else:
        profile.suitable_for_agent = None
    unresolved_acp = profile.acp_tool_event_status in {
        STATE_TIMEOUT,
        STATE_ERROR,
        STATE_UNSUPPORTED,
    }
    if profile.ram_suitable is False:
        profile.suitable_for_agent = False
    elif state in {
        CAP_TOOL_CALL_UNSUPPORTED,
        CAP_TOOL_SELECTION_UNRELIABLE,
        CAP_VERIFICATION_FAILED,
    } and not unresolved_acp:
        profile.suitable_for_agent = False
    elif (
        state == CAP_TOOL_CALL_VERIFIED
        and profile.ram_suitable is not False
        and not unresolved_acp
    ):
        profile.suitable_for_agent = True


def classify_categories(
    profile: ModelCompatibilityProfile,
) -> list[str]:
    categories = [CAPABILITY_CHAT]
    name = profile.model.lower()
    family = profile.family.lower()
    if any(hint in name or hint in family for hint in _CODE_FAMILY_HINTS):
        categories.append(CAPABILITY_CODE_COMPLETION)
    state = str(profile.capability_state or CAP_UNKNOWN)
    if state == CAP_TOOL_CALL_VERIFIED or (state == CAP_UNKNOWN and profile.tool_call_verified is True):
        categories.append(CAPABILITY_TOOL_CALLING)
        if (
            (profile.context_length or 0) >= _LONG_AGENT_MIN_CONTEXT
            and profile.ram_suitable is not False
        ):
            categories.append(CAPABILITY_LONG_AGENT)
    return categories


def build_profile(
    model: str,
    *,
    show: dict[str, Any] | None = None,
    size_bytes: int = 0,
    capability: Any | None = None,
    hardware: HardwareSnapshot | None = None,
) -> ModelCompatibilityProfile:
    """Build a compatibility profile from real Ollama metadata + probe records."""
    meta = _metadata_from_show(show or {})
    parameter_billions = parse_parameter_billions(meta.get("parameter_size", ""))
    capabilities = show.get("capabilities") if isinstance(show, dict) else None
    metadata_tools = (
        "tools" in {str(item).lower() for item in capabilities}
        if isinstance(capabilities, list)
        else None
    )
    profile = ModelCompatibilityProfile(
        model=model,
        family=meta.get("family", ""),
        quantization=meta.get("quantization", ""),
        parameter_size=meta.get("parameter_size", ""),
        parameter_billions=parameter_billions,
        context_length=meta.get("context_length"),
        size_bytes=size_bytes,
        metadata_tool_capable=metadata_tools,
        memory_estimate_gb=_memory_estimate(
            model, size_bytes, parameter_billions, meta.get("quantization", "")
        ),
        streaming_supported=None,
    )
    if hardware is not None and profile.memory_estimate_gb is not None:
        catalog_profile = _catalog_profile(model)
        if catalog_profile is not None:
            fit_status, notes = fits_hardware(catalog_profile, hardware)
            profile.ram_suitable = fit_status == "compatible"
            profile.notes.extend(notes)
        else:
            available = hardware.ram_available_gb
            if available is None:
                available = hardware.ram_total_gb
            if available is not None:
                profile.ram_suitable = profile.memory_estimate_gb <= available - 1.0
                if not profile.ram_suitable:
                    profile.notes.append(
                        f"Estimated memory {profile.memory_estimate_gb:.1f} GB does not fit "
                        f"in {available:.1f} GB available RAM"
                    )
    if capability is not None:
        profile.tool_call_verified = getattr(capability, "tool_call_ok", None)
        streaming = getattr(capability, "streaming_ok", None)
        if streaming is None and getattr(capability, "smoke_ok", None) is not None:
            streaming = bool(capability.smoke_ok)
        profile.streaming_supported = streaming
        probe_detail = str(getattr(capability, "probe_detail", "") or "")
        if "json" in probe_detail.lower() or "structured" in probe_detail.lower():
            profile.structured_output_ok = True
        for cap_field, attr in (
            ("acp_selectable_ok", "acp_selectable_status"),
            ("acp_plain_text_ok", "acp_plain_text_status"),
            ("acp_tool_event_ok", "acp_tool_event_status"),
            ("acp_readonly_tool_ok", "acp_readonly_tool_status"),
            ("acp_repeated_single_ok", "acp_repeated_single_status"),
            ("acp_multi_tool_ok", "acp_multi_tool_status"),
            ("acp_custom_tools_ok", "acp_custom_tools_status"),
            (
                "acp_custom_tool_permissions_ok",
                "acp_custom_tool_permissions_status",
            ),
            ("acp_coding_analysis_ok", "acp_coding_analysis_status"),
            ("acp_secret_file_denied_ok", "acp_secret_file_denied_status"),
            ("acp_outside_workspace_denied_ok", "acp_outside_workspace_denied_status"),
            ("acp_write_denied_ok", "acp_write_denied_status"),
            ("acp_cancellation_ok", "acp_cancellation_status"),
            ("write_edit_ok", "write_edit_status"),
        ):
            value = getattr(capability, cap_field, None)
            if value is not None:
                setattr(profile, attr, state_from_flag(bool(value)))
        profile.capability_state = resolve_capability_state(capability)
        profile.tool_selection_ok = getattr(capability, "tool_selection_ok", None)
        profile.mcp_compatible = getattr(capability, "mcp_compatible", None)
        profile.failure_reason = str(getattr(capability, "failure_reason", "") or "")
        profile.model_digest = str(getattr(capability, "model_digest", "") or "")
    profile.installed_status = state_from_flag(profile.installed)
    profile.loaded_status = state_from_flag(profile.loaded_in_ollama)
    profile.direct_text_status = state_from_flag(profile.streaming_supported)
    profile.direct_tool_status = state_from_flag(profile.tool_call_verified)
    profile.categories = classify_categories(profile)
    refresh_agent_suitability(profile)
    return profile


def apply_runtime_evidence(
    profile: ModelCompatibilityProfile,
    *,
    loaded_in_ollama: bool | None = None,
    acp_advertised: bool | None = None,
    session_selectable: bool | None = None,
    readonly_tool_task_verified: bool | None = None,
    direct_text_status: str | None = None,
    direct_tool_status: str | None = None,
    direct_streaming_tool_status: str | None = None,
    acp_selectable_status: str | None = None,
    acp_plain_text_status: str | None = None,
    acp_tool_event_status: str | None = None,
    acp_readonly_tool_status: str | None = None,
    acp_multi_tool_status: str | None = None,
    context_budget: int | None = None,
    first_token_seconds: float | None = None,
    total_response_seconds: float | None = None,
    memory_usage_mb: float | None = None,
    last_verified_at: str = "",
    note: str = "",
) -> ModelCompatibilityProfile:
    """Apply measured runtime facts without inflating compatibility claims.

    Ollama's ``tools`` metadata or an ACP advertisement alone never marks a
    model as tool-capable; only a real structured tool-call result does.
    """
    if loaded_in_ollama is not None:
        profile.loaded_in_ollama = bool(loaded_in_ollama)
        profile.loaded_status = state_from_flag(bool(loaded_in_ollama))
    if acp_advertised is not None:
        profile.acp_advertised = bool(acp_advertised)
    if session_selectable is not None:
        profile.session_selectable = bool(session_selectable)
        profile.acp_selectable_status = state_from_flag(bool(session_selectable))
    if readonly_tool_task_verified is not None:
        profile.readonly_tool_task_verified = bool(readonly_tool_task_verified)
        profile.tool_call_verified = bool(readonly_tool_task_verified)
        profile.acp_readonly_tool_status = state_from_flag(bool(readonly_tool_task_verified))
    for value, attr in (
        (direct_text_status, "direct_text_status"),
        (direct_tool_status, "direct_tool_status"),
        (direct_streaming_tool_status, "direct_streaming_tool_status"),
        (acp_selectable_status, "acp_selectable_status"),
        (acp_plain_text_status, "acp_plain_text_status"),
        (acp_tool_event_status, "acp_tool_event_status"),
        (acp_readonly_tool_status, "acp_readonly_tool_status"),
        (acp_multi_tool_status, "acp_multi_tool_status"),
    ):
        if value in VALID_STATES:
            setattr(profile, attr, value)
    if (
        profile.direct_tool_status == STATE_PASS
        and profile.acp_tool_event_status == STATE_TIMEOUT
    ):
        warning = (
            "Direct structured tool calling passed, but genuine ACP tool execution timed out; "
            "Kilo ACP agent compatibility remains unverified."
        )
        if warning not in profile.notes:
            profile.notes.append(warning)
    evidence = (
        profile.acp_readonly_tool_status
        if profile.acp_readonly_tool_status in {STATE_PASS, STATE_FAIL}
        else (
            profile.direct_tool_status
            if profile.direct_tool_status in {STATE_PASS, STATE_FAIL}
            else STATE_NOT_TESTED
        )
    )
    if evidence == STATE_PASS:
        profile.tool_call_verified = True
        profile.capability_state = CAP_TOOL_CALL_VERIFIED
    elif evidence == STATE_FAIL:
        profile.tool_call_verified = False
        if profile.capability_state in {CAP_UNKNOWN, CAP_TEXT_VERIFIED, ""}:
            profile.capability_state = CAP_TOOL_CALL_UNSUPPORTED
    if context_budget is not None:
        profile.context_budget = int(context_budget)
    if first_token_seconds is not None:
        profile.first_token_seconds = float(first_token_seconds)
    if total_response_seconds is not None:
        profile.total_response_seconds = float(total_response_seconds)
    if memory_usage_mb is not None:
        profile.memory_usage_mb = float(memory_usage_mb)
    if last_verified_at:
        profile.last_verified_at = last_verified_at
    elif any(
        value is not None
        for value in (
            loaded_in_ollama,
            session_selectable,
            readonly_tool_task_verified,
            direct_text_status,
            direct_tool_status,
            direct_streaming_tool_status,
            acp_plain_text_status,
            acp_tool_event_status,
            acp_multi_tool_status,
        )
    ):
        profile.last_verified_at = time.strftime("%Y-%m-%d %H:%M:%S")
    if note:
        profile.notes.append(note)
    profile.categories = classify_categories(profile)
    refresh_agent_suitability(profile)
    return profile


def build_compatibility_report(
    models: list[dict[str, Any]],
    show_fn: ShowFn,
    *,
    store: ModelCapabilityStore | None = None,
    hardware: HardwareSnapshot | None = None,
    provider: str = "ollama",
    loaded_models: list[str] | set[str] | None = None,
    acp_models: list[str] | set[str] | None = None,
) -> list[ModelCompatibilityProfile]:
    """Build profiles for installed Ollama models (from ``/api/tags`` rows)."""
    capability_store = store
    loaded = {
        str(name).removeprefix("ollama/").strip().lower()
        for name in (loaded_models or [])
        if str(name).strip()
    }
    advertised = {
        str(name).removeprefix("ollama/").strip().lower()
        for name in (acp_models or [])
        if str(name).strip()
    }
    profiles: list[ModelCompatibilityProfile] = []
    for entry in models:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("model") or "")
        if not name:
            continue
        try:
            show = show_fn(name)
        except Exception:
            show = {}
        size_bytes = int(entry.get("size") or 0)
        capability = None
        if capability_store is not None:
            try:
                capability = capability_store.get(name, provider)
            except Exception:
                capability = None
        profile = build_profile(
            name,
            show=show if isinstance(show, dict) else {},
            size_bytes=size_bytes,
            capability=capability,
            hardware=hardware,
        )
        clean = name.removeprefix("ollama/").strip().lower()
        if loaded_models is not None:
            profile.loaded_in_ollama = clean in loaded
            profile.loaded_status = state_from_flag(profile.loaded_in_ollama)
        if acp_models is not None:
            profile.acp_advertised = clean in advertised
        profiles.append(profile)
    return profiles


def verify_model_capabilities(
    model: str,
    post_json: Callable[[str, dict[str, Any]], dict[str, Any]],
    *,
    store: ModelCapabilityStore | None = None,
    provider: str = "ollama",
    hardware: HardwareSnapshot | None = None,
) -> tuple[Any, ModelCompatibilityProfile]:
    """Run the real 5-point Ollama probe and persist what actually worked."""
    from aura.core.capability_probe import run_capability_probe

    result = run_capability_probe(model, post_json)
    if store is not None:
        store.update(
            model,
            provider,
            smoke_ok=bool(result.chat_ok),
            smoke_detail=str(result.details.get("chat", ""))[:200],
            tool_call_ok=result.tool_call_ok,
            tool_call_detail=str(result.details.get("tool_call", ""))[:200],
            probe_passed=result.passed,
            probe_detail=(
                f"{result.passed}/5"
                f" stream={'yes' if result.streaming_ok else 'no'}"
                f" json={'yes' if result.structured_output_ok else 'no'}"
                f" tool={'yes' if result.tool_call_ok else 'no'}"
                f" loop={'yes' if result.tool_continuation_ok else 'unknown'}"
            ),
            streaming_ok=result.streaming_ok,
            structured_output_ok=result.structured_output_ok,
            last_tested_at=__import__("time").strftime("%Y-%m-%d %H:%M:%S"),
        )
    capability = store.get(model, provider) if store is not None else None
    profile = build_profile(
        model,
        show={"details": {"family": result.family, "quantization_level": result.quantization}},
        capability=capability,
        hardware=hardware,
    )
    if result.context_length is not None:
        profile.context_length = result.context_length
    profile.categories = classify_categories(profile)
    return result, profile


def selection_warning(
    model: str,
    *,
    tool_call_ok: bool | None = None,
    acp_verified: bool | None = None,
    capability_state: str = "",
    failure_reason: str = "",
) -> str:
    """User-facing compatibility warning; never performs a silent switch."""
    clean = str(model or "").strip()
    if not clean.startswith("ollama/"):
        return ""
    state = str(capability_state or "").strip().upper()
    if state not in {
        CAP_UNKNOWN,
        CAP_TEXT_VERIFIED,
        CAP_TOOL_CALL_VERIFIED,
        CAP_TOOL_SELECTION_UNRELIABLE,
        CAP_TOOL_CALL_UNSUPPORTED,
        CAP_VERIFICATION_FAILED,
    }:
        if acp_verified is True or tool_call_ok is True:
            state = CAP_TOOL_CALL_VERIFIED
        elif tool_call_ok is False or acp_verified is False:
            state = CAP_TOOL_CALL_UNSUPPORTED
        else:
            state = CAP_UNKNOWN
    if state == CAP_TOOL_CALL_VERIFIED:
        return ""
    if state == CAP_TOOL_CALL_UNSUPPORTED:
        return (
            f"{clean} failed structured tool-call validation: the model returned "
            "plain text instead of structured tool calls. The current selection was not changed; "
            "continue only for text-only work."
        )
    if state == CAP_TOOL_SELECTION_UNRELIABLE:
        return (
            f"{clean} emits structured tool calls but failed tool-selection validation (wrong tool, "
            "invalid arguments, or unreliable repeats). The current selection was not changed; tool "
            "execution may not work reliably."
        )
    if state == CAP_VERIFICATION_FAILED:
        detail = f": {failure_reason}" if failure_reason else "."
        return (
            f"{clean} failed capability verification{detail} The current selection was not changed."
        )
    if state == CAP_TEXT_VERIFIED:
        return (
            f"{clean} has no verified structured tool-call evidence through Kilo ACP (text generation "
            "passed). Run the compatibility check before relying on agent tools; the current "
            "selection was not changed."
        )
    return (
        f"{clean} has no verified structured tool-call evidence through Kilo ACP. "
        "Run the compatibility check before relying on agent tools; the current selection was not changed."
    )


_OPT_OUT_TOOL_PHRASES = (
    "no tools",
    "without tools",
    "do not use tools",
    "don't use tools",
    "plain text only",
    "just answer",
    "answer only",
)


def prompt_requires_tools(prompt: str) -> bool:
    """Conservative task classification for local-model gating.

    The agent dock is a coding surface, so prompts require tools unless the
    user explicitly opts out of tool use.
    """
    text = str(prompt or "").strip().lower()
    if not text:
        return False
    return not any(phrase in text for phrase in _OPT_OUT_TOOL_PHRASES)


@dataclass
class CapabilityGateDecision:
    allowed: bool
    requires_acknowledgement: bool = False
    state: str = CAP_UNKNOWN
    reason: str = ""
    warning: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def capability_gate(
    model: str,
    *,
    state: str = CAP_UNKNOWN,
    requires_tools: bool = True,
    acknowledged: bool = False,
    allow_unverified: bool = False,
    failure_reason: str = "",
) -> CapabilityGateDecision:
    """Decide whether a local model may run a task without silent switching."""
    clean = str(model or "").strip()
    normalized = str(state or "").strip().upper() or CAP_UNKNOWN
    if normalized not in {
        CAP_UNKNOWN,
        CAP_TEXT_VERIFIED,
        CAP_TOOL_CALL_VERIFIED,
        CAP_TOOL_SELECTION_UNRELIABLE,
        CAP_TOOL_CALL_UNSUPPORTED,
        CAP_VERIFICATION_FAILED,
    }:
        normalized = CAP_UNKNOWN
    warning = selection_warning(
        clean if clean.startswith("ollama/") else f"ollama/{clean}",
        capability_state=normalized,
        failure_reason=failure_reason,
    )
    if not requires_tools:
        return CapabilityGateDecision(
            allowed=True,
            requires_acknowledgement=False,
            state=normalized,
            warning="",
        )
    if normalized == CAP_TOOL_CALL_VERIFIED:
        return CapabilityGateDecision(
            allowed=True,
            requires_acknowledgement=False,
            state=normalized,
            warning="",
        )
    if acknowledged or allow_unverified:
        return CapabilityGateDecision(
            allowed=True,
            requires_acknowledgement=False,
            state=normalized,
            reason=(
                "Unverified model allowed by explicit acknowledgement; tool execution is not guaranteed."
            ),
            warning=warning,
        )
    return CapabilityGateDecision(
        allowed=False,
        requires_acknowledgement=True,
        state=normalized,
        reason="Model is not verified for structured tool calling; explicit acknowledgement is required.",
        warning=warning,
    )


def recommend_for_agent(
    profiles: list[ModelCompatibilityProfile],
) -> list[ModelCompatibilityProfile]:
    """Rank installed models for agentic coding work.

    Verified tool-capable models that fit in RAM come first, then untested
    models, then models that failed the tool-call probe or do not fit.
    """
    def rank(profile: ModelCompatibilityProfile) -> tuple[int, int, float]:
        if profile.tool_call_verified is True and profile.ram_suitable is not False:
            bucket = 0
        elif profile.tool_call_verified is None and profile.ram_suitable is not False:
            bucket = 1
        else:
            bucket = 2
        context_bonus = -(profile.context_length or 0)
        memory = profile.memory_estimate_gb or 999.0
        return (bucket, context_bonus, memory)

    return sorted(profiles, key=rank)


def describe_profiles(profiles: list[ModelCompatibilityProfile]) -> str:
    if not profiles:
        return "No local Ollama models detected."
    lines = [profile.summary() for profile in profiles]
    return "\n".join(lines)


@dataclass
class ModelRoutingDecision:
    requested: str
    selected: str
    allowed: bool
    reason: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clean(model: str) -> str:
    return str(model or "").strip().removeprefix("ollama/")


def resolve_agent_model(
    requested: str,
    installed: list[str],
    *,
    profile: ModelCompatibilityProfile | None = None,
    active_task_model: str = "",
    fallback_model: str = "",
) -> ModelRoutingDecision:
    """Decide whether ``requested`` can run the agent right now.

    Explicit selection is honoured; only missing models are blocked. A
    fallback is applied only when the caller supplies an explicitly
    configured ``fallback_model``.
    """
    wanted = _clean(requested)
    warnings: list[str] = []
    if active_task_model and active_task_model != wanted:
        return ModelRoutingDecision(
            requested=wanted,
            selected=active_task_model,
            allowed=False,
            reason=(
                f"Cannot switch to '{wanted}' while a task is running on "
                f"'{_clean(active_task_model)}'. Wait for it to finish or cancel it."
            ),
        )
    available = {_clean(name): name for name in installed}
    if wanted and wanted not in available:
        selected = ""
        reason = f"Requested model '{wanted}' is not installed."
        if fallback_model and _clean(fallback_model) in available:
            selected = _clean(fallback_model)
            reason += f" Using configured fallback '{selected}'."
        elif installed:
            reason += " Installed models: " + ", ".join(sorted(available))
        return ModelRoutingDecision(
            requested=wanted,
            selected=selected,
            allowed=bool(selected),
            reason=reason,
            warnings=warnings,
        )
    if profile is not None:
        if profile.tool_call_verified is False:
            warnings.append(
                f"'{wanted}' failed the structured tool-call probe; the model may emit "
                "tool calls as plain text."
            )
        if profile.ram_suitable is False:
            warnings.append(
                f"'{wanted}' may not fit in the currently available memory."
            )
    return ModelRoutingDecision(
        requested=wanted,
        selected=wanted,
        allowed=bool(wanted),
        warnings=warnings,
    )
