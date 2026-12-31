"""Direct coverage for small frontend-adjacent modules."""
from __future__ import annotations

from aura.ai.model_registry import (
    PRESETS,
    all_providers,
    presets_for_provider,
    provider_label,
)


def test_every_provider_has_presets_and_a_label() -> None:
    providers = all_providers()
    assert len(providers) == len(set(providers))
    for provider in providers:
        assert provider_label(provider)
        assert all(preset.provider == provider for preset in presets_for_provider(provider))
    assert all(preset.provider in providers for preset in PRESETS)
    assert presets_for_provider("ollama")
    assert presets_for_provider("unknown-provider") == []
    assert all(preset.context_length > 0 for preset in PRESETS)


def test_provider_label_falls_back_to_raw_name() -> None:
    assert provider_label("ollama") == "Ollama (local)"
    assert provider_label("custom-x") == "custom-x"
