"""AI provider interfaces and base types."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ChatMessage:
    role: str  # system|user|assistant|tool
    content: str = ""
    name: str = ""
    tool_call_id: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ModelInfo:
    id: str
    provider: str
    label: str = ""
    context_length: int = 0


@dataclass
class StreamChunk:
    delta: str = ""
    done: bool = False
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    raw: dict[str, Any] | None = None
    thinking: str = ""
    prompt_tokens: int = 0
    eval_tokens: int = 0


