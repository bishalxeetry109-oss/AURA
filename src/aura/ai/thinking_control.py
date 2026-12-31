"""Supported thinking-model provider options for local Ollama models.

Ollama 0.40.x accepts ``think`` as a boolean or one of the named levels
``low``, ``medium``, ``high`` and ``max``.  Whether a model honours the option
is determined from its ``/api/show`` capabilities, never from its name.
"""
from __future__ import annotations

import threading
import time
from typing import Any

THINK_PARAMETER = "think"
THINKING_CAPABILITY = "thinking"
NAMED_THINK_VALUES = ("low", "medium", "high", "max")

# The capability never changes for an installed model, but the cache still
# expires so a replaced model tag is re-probed. Keeping it avoids a blocking
# /api/show call on the GUI-thread config-sync path.
_THINKING_CACHE_TTL_SECONDS = 600.0
_THINKING_CACHE: dict[tuple[str, str], tuple[float, bool | None]] = {}
_THINKING_CACHE_LOCK = threading.Lock()


class UnsupportedThinkingOption(ValueError):
    """Raised when a model or runtime does not support the requested option."""

def supports_thinking(show: dict[str, Any] | None) -> bool:
    """Return True only when Ollama metadata advertises the thinking capability."""
    if not isinstance(show, dict):
        return False
    capabilities = show.get("capabilities")
    if not isinstance(capabilities, list):
        return False
    return any(str(item).strip().lower() == THINKING_CAPABILITY for item in capabilities)

def normalize_thinking_option(value: Any) -> bool | str:
    """Validate a runtime-supported ``think`` value and normalize strings."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in NAMED_THINK_VALUES:
            return cleaned
    raise UnsupportedThinkingOption(
        "Unsupported think option. The installed Ollama runtime accepts true, false, "
        "or one of low, medium, high, max."
    )

def cached_thinking_option(base_url: str, model_name: str) -> tuple[bool, bool | None]:
    """Return ``(known, value)`` from the in-process capability cache."""
    now = time.monotonic()
    with _THINKING_CACHE_LOCK:
        entry = _THINKING_CACHE.get((base_url, model_name))
    if entry is None or now - entry[0] > _THINKING_CACHE_TTL_SECONDS:
        return False, None
    return True, entry[1]

def agent_thinking_option(
    base_url: str,
    model_name: str,
    *,
    timeout: float = 120.0,
) -> bool | None:
    """Return ``False`` for thinking models used by the local coding agent.

    Extended reasoning burns the prompt budget and stalls tool calls on small
    local models, so the local agent disables it only when the model advertises
    the capability. Results are cached so repeated config syncs do not block
    on ``/api/show``.
    """
    known, value = cached_thinking_option(base_url, model_name)
    if known:
        return value
    try:
        from aura.integrations.ollama_runtime import OllamaRuntimeManager

        show = OllamaRuntimeManager(base_url).show_model(model_name, timeout=timeout)
    except Exception:
        return None
    if not isinstance(show, dict) or show.get("error"):
        return None
    result = False if supports_thinking(show) else None
    with _THINKING_CACHE_LOCK:
        _THINKING_CACHE[(base_url, model_name)] = (time.monotonic(), result)
    return result
