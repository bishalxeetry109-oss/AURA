"""Supported thinking-model provider options for local Ollama models.

Ollama 0.40.x accepts ``think`` as a boolean or one of the named levels
``low``, ``medium``, ``high`` and ``max``.  Whether a model honours the option
is determined from its ``/api/show`` capabilities, never from its name.
"""
from __future__ import annotations

from typing import Any

THINK_PARAMETER = "think"
THINKING_CAPABILITY = "thinking"
NAMED_THINK_VALUES = ("low", "medium", "high", "max")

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

def agent_thinking_option(base_url: str, model_name: str) -> bool | None:
    """Return ``False`` for thinking models used by the local coding agent.

    Extended reasoning burns the prompt budget and stalls tool calls on small
    local models, so the local agent disables it only when the model advertises
    the capability.
    """
    try:
        from aura.integrations.ollama_runtime import OllamaRuntimeManager

        show = OllamaRuntimeManager(base_url).show_model(model_name)
    except Exception:
        return None
    return False if supports_thinking(show) else None
