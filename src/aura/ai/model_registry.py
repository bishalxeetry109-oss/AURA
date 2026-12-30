"""Model presets for the local Ollama provider."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPreset:
    id: str
    provider: str
    label: str
    base_url: str = ""
    context_length: int = 4096


PRESETS: list[ModelPreset] = [
    ModelPreset("qwen2.5-coder:1.5b", "ollama", "Qwen 2.5 Coder 1.5B (local)", context_length=8192),
    ModelPreset("qwen2.5-coder:3b", "ollama", "Qwen 2.5 Coder 3B (local)", context_length=32768),
    ModelPreset("qwen2.5-coder:7b", "ollama", "Qwen 2.5 Coder 7B (local)", context_length=32768),
    ModelPreset("granite4.1:3b", "ollama", "Granite 4.1 3B (local)", context_length=8192),
    ModelPreset("qwen3-coder:30b", "ollama", "Qwen3 Coder 30B (local, large)", context_length=32768),
    ModelPreset("devstral:24b", "ollama", "Devstral 24B (local, large)", context_length=32768),
    ModelPreset("llama3.2:3b", "ollama", "Llama 3.2 3B (local)", context_length=128000),
    ModelPreset("mistral:7b", "ollama", "Mistral 7B (local)", context_length=32768),
    ModelPreset("qwen2.5-coder:3b", "ollama_v1", "Qwen2.5 Coder 3B via /v1", base_url="http://127.0.0.1:11434/v1", context_length=32768),
    ModelPreset("qwen2.5-coder:7b", "ollama_v1", "Qwen2.5 Coder 7B via /v1", base_url="http://127.0.0.1:11434/v1", context_length=32768),
]

_PROVIDER_LABELS: dict[str, str] = {
    "ollama": "Ollama (local)",
    "ollama_v1": "Ollama /v1 (local OpenAI-compatible)",
}


def presets_for_provider(provider: str) -> list[ModelPreset]:
    return [p for p in PRESETS if p.provider == provider]


def provider_label(provider: str) -> str:
    return _PROVIDER_LABELS.get(provider, provider)


def all_providers() -> list[str]:
    return ["ollama", "ollama_v1"]
