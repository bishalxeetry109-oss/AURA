"""Model compatibility badge text for the chat model selector.

Derives a short status label strictly from stored capability records — never
from model names — so the chat header never implies unverified support.
"""
from __future__ import annotations

from typing import Any


def compat_badge(model_id: str, record: Any) -> tuple[str, str]:
    """Return ``(label, tone)`` for a selected model.

    Tones: ``success`` (verified tool/ACP support), ``warning`` (limited or
    unverified), ``neutral`` (no selection or unrecorded). An empty label
    hides the chip.
    """
    model = str(model_id or "").strip()
    if not model:
        return ("", "neutral")
    if record is None:
        return ("Unverified", "warning")
    state = str(getattr(record, "capability_state", "") or "").strip().upper()
    if state:
        labels = {
            "TOOL_CALL_VERIFIED": ("Tool-ready", "success"),
            "TOOL_SELECTION_UNRELIABLE": ("Tool selection unreliable", "warning"),
            "TOOL_CALL_UNSUPPORTED": ("Tools unsupported", "warning"),
            "VERIFICATION_FAILED": ("Verification failed", "warning"),
            "TEXT_VERIFIED": ("Text only", "warning"),
            "UNKNOWN": ("Unverified", "warning"),
        }
        if state in labels:
            return labels[state]
    tool_ok = getattr(record, "tool_call_ok", None)
    acp_ok = any(
        bool(getattr(record, name, None))
        for name in ("acp_tool_event_ok", "acp_readonly_tool_ok", "acp_multi_tool_ok")
    )
    if tool_ok or acp_ok:
        return ("Tool-ready", "success")
    if tool_ok is False or getattr(record, "acp_tool_event_ok", None) is False:
        return ("Limited", "warning")
    return ("Unverified", "warning")


def status_record(model_id: str) -> Any:
    """Load the stored capability record for ``model_id`` (None when absent)."""
    model = str(model_id or "").strip()
    if not model:
        return None
    name = model.removeprefix("ollama/")
    try:
        from aura.ai.model_capabilities import ModelCapabilityStore

        return ModelCapabilityStore().get(name, "ollama")
    except Exception:
        return None
