"""Model-aware prompt budgeting for Kilo ACP + local Ollama agents.

The budget is derived from actual model/runtime evidence first, then the
configured limit. It never claims an effective context higher than the Ollama
runner will actually use, because Ollama silently truncates prompts above its
slot context (defaulting to 4096 for many external servers).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from aura.core.context_budget import estimate_tokens

DEFAULT_OLLAMA_EXTERNAL_CONTEXT = 4096
DEFAULT_OUTPUT_RESERVE = 2048
MIN_OUTPUT_RESERVE = 256
PROMPT_SAFETY_MARGIN_TOKENS = 128


class PromptBudgetError(ValueError):
    """The prompt cannot fit while preserving required instructions."""

    def __init__(self, message: str, *, budget: PromptBudget | None = None) -> None:
        super().__init__(message)
        self.budget = budget


@dataclass(frozen=True)
class PromptBudget:
    model: str
    model_context: int
    configured_context: int
    runtime_context: int
    effective_context: int
    output_reserve: int
    available_input: int
    estimated_prompt_tokens: int = 0
    components: dict[str, int] = field(default_factory=dict)
    context_source: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def overflow_tokens(self) -> int:
        return max(0, self.estimated_prompt_tokens - self.available_input)

    @property
    def fits(self) -> bool:
        return self.overflow_tokens == 0

    @property
    def pct(self) -> int:
        if self.available_input <= 0:
            return 100
        return min(100, round(self.estimated_prompt_tokens / self.available_input * 100))

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["overflow_tokens"] = self.overflow_tokens
        data["fits"] = self.fits
        data["pct"] = self.pct
        return data

    def summary(self) -> str:
        return (
            f"Prompt budget: ~{self.estimated_prompt_tokens:,} / {self.available_input:,} "
            f"input tokens (effective context {self.effective_context:,}, "
            f"output reserve {self.output_reserve:,}, source {self.context_source or 'unknown'})"
        )


def reserve_output_tokens(
    effective_context: int,
    configured_output: int | None = None,
) -> int:
    """Reserve output tokens without letting output consume most of a small window."""
    context = max(512, int(effective_context or 0))
    configured = int(configured_output or 0)
    soft_cap = max(MIN_OUTPUT_RESERVE, context // 4)
    if configured <= 0:
        return min(DEFAULT_OUTPUT_RESERVE, soft_cap)
    return max(MIN_OUTPUT_RESERVE, min(configured, soft_cap, max(MIN_OUTPUT_RESERVE, context - 256)))


def compute_prompt_budget(
    *,
    model: str = "",
    model_context: int | None = None,
    configured_context: int | None = None,
    runtime_context: int | None = None,
    runtime_source: str = "",
    configured_output: int | None = None,
    prompt_tokens: int = 0,
    components: dict[str, int] | None = None,
) -> PromptBudget:
    """Resolve the safe effective context and available input budget."""
    model_ctx = int(model_context or 0)
    configured_ctx = int(configured_context or 0)
    runtime_ctx = int(runtime_context or 0)
    warnings: list[str] = []

    if model_ctx <= 0:
        warnings.append("Model supported context is unknown; treating the configured limit conservatively.")
    if configured_ctx <= 0:
        warnings.append("Configured context limit is missing; using the runtime/default context.")
    if runtime_ctx <= 0:
        warnings.append("Runtime Ollama context is unverified; assuming the conservative 4096-token default.")

    candidates = [value for value in (model_ctx, configured_ctx) if value > 0]
    effective = min(candidates) if candidates else (runtime_ctx or DEFAULT_OLLAMA_EXTERNAL_CONTEXT)
    source = "model+config"
    if runtime_ctx > 0:
        if runtime_ctx < effective:
            effective = runtime_ctx
            source = runtime_source or "runtime-loaded"
            warnings.append(
                f"Configured limit ({configured_ctx or model_ctx or 'unknown'}) exceeds the actual "
                f"Ollama slot context ({runtime_ctx}); budgeting to {runtime_ctx} to avoid silent truncation."
            )
        elif source == "model+config":
            source = runtime_source or "runtime-loaded"
    else:
        effective = min(effective, DEFAULT_OLLAMA_EXTERNAL_CONTEXT)
        source = runtime_source or "external-default"
        warnings.append(
            "Ollama is externally managed or no runner context was reported; effective context "
            f"capped at {DEFAULT_OLLAMA_EXTERNAL_CONTEXT}. Start Ollama with OLLAMA_CONTEXT_LENGTH "
            "or use a verified model configuration for larger prompts."
        )
    if effective <= 0:
        effective = DEFAULT_OLLAMA_EXTERNAL_CONTEXT
    reserve = reserve_output_tokens(effective, configured_output)
    available = max(0, effective - reserve - PROMPT_SAFETY_MARGIN_TOKENS)
    if available <= 0:
        warnings.append(
            f"Effective context {effective} cannot fit an output reserve of {reserve} tokens."
        )
    comp = {str(k): int(v) for k, v in (components or {}).items() if int(v or 0) > 0}
    estimated = max(int(prompt_tokens or 0), sum(comp.values()))
    return PromptBudget(
        model=model,
        model_context=model_ctx,
        configured_context=configured_ctx,
        runtime_context=runtime_ctx,
        effective_context=effective,
        output_reserve=reserve,
        available_input=available,
        estimated_prompt_tokens=estimated,
        components=comp,
        context_source=source,
        warnings=warnings,
    )


def with_prompt_estimate(
    budget: PromptBudget,
    prompt_tokens: int,
    components: dict[str, int] | None = None,
) -> PromptBudget:
    comp = {str(k): int(v) for k, v in (components or budget.components).items() if int(v or 0) > 0}
    estimated = max(int(prompt_tokens or 0), sum(comp.values()))
    return PromptBudget(
        model=budget.model,
        model_context=budget.model_context,
        configured_context=budget.configured_context,
        runtime_context=budget.runtime_context,
        effective_context=budget.effective_context,
        output_reserve=budget.output_reserve,
        available_input=budget.available_input,
        estimated_prompt_tokens=estimated,
        components=comp,
        context_source=budget.context_source,
        warnings=list(budget.warnings),
    )


def trim_text_to_tokens(text: str, max_tokens: int, *, keep: str = "head") -> str:
    """Trim non-critical context text to an estimated token budget."""
    if max_tokens <= 0 or not text:
        return ""
    if estimate_tokens(text) <= max_tokens:
        return text
    chars = max(1, max_tokens * 4)
    if keep == "tail":
        return text[-chars:]
    if keep == "middle":
        half = chars // 2
        return text[:half] + "\n…[context trimmed]…\n" + text[-half:]
    return text[:chars]


def trim_attachments(
    attachments: list[tuple[str, str]],
    *,
    max_tokens: int,
) -> tuple[list[tuple[str, str]], int]:
    """Keep the most relevant attachments within a total token budget.

    Preserves label ordering and never returns a partial file when the budget
    is exhausted; oversized attachments are trimmed with an explicit marker.
    """
    if max_tokens <= 0:
        return [], 0
    kept: list[tuple[str, str]] = []
    used = 0
    remaining = max_tokens
    for label, body in attachments:
        if remaining <= 0:
            break
        tokens = estimate_tokens(body)
        if tokens <= remaining:
            kept.append((label, body))
            used += tokens
            remaining -= tokens
        else:
            # Reserve space for truncation marker and trim the text itself.
            trimmed = trim_text_to_tokens(body, max(1, remaining - 8), keep="head")
            if trimmed:
                trimmed += "\n…[attachment trimmed to fit context budget]…"
                kept.append((label, trimmed))
                used += estimate_tokens(trimmed)
            break
    return kept, used


def budgeted_prompt(
    *,
    system: str,
    user: str,
    tools: str = "",
    history: list[str] | None = None,
    attachments: list[str] | None = None,
    budget: PromptBudget,
) -> tuple[str, dict[str, Any]]:
    """Assemble a prompt with protected system/tools and trimmed history/attachments.

    System instructions, safety policies and tool schemas are never trimmed. If
    those required sections alone exceed the input budget, PromptBudgetError is
    raised so the caller can explain the configuration problem instead of
    silently degrading the request.
    """
    history_list = list(history or [])
    attachment_list = list(attachments or [])
    system_tokens = estimate_tokens(system)
    tools_tokens = estimate_tokens(tools)
    user_tokens = estimate_tokens(user)
    required = system_tokens + tools_tokens + user_tokens
    if required > budget.available_input:
        over = required - budget.available_input
        raise PromptBudgetError(
            f"The current task requires at least ~{required:,} input tokens "
            f"(system {system_tokens:,}, tools {tools_tokens:,}, user {user_tokens:,}) but only "
            f"{budget.available_input:,} are available after reserving {budget.output_reserve:,} "
            f"output tokens from the {budget.effective_context:,}-token context. "
            f"Shrink the request by ~{over:,} tokens, raise OLLAMA_CONTEXT_LENGTH on the Ollama "
            "server, or select a model/configuration with a larger effective context.",
            budget=budget,
        )
    remaining = budget.available_input - required
    history_kept: list[str] = []
    history_tokens = 0
    # Keep recent history first.
    for entry in reversed(history_list):
        tokens = estimate_tokens(entry)
        if tokens <= remaining:
            history_kept.append(entry)
            history_tokens += tokens
            remaining -= tokens
        else:
            trimmed = trim_text_to_tokens(entry, remaining, keep="tail")
            if trimmed:
                history_kept.append(trimmed)
                history_tokens += estimate_tokens(trimmed)
                remaining = max(0, remaining - estimate_tokens(trimmed))
            break
    history_kept.reverse()
    kept_attachments: list[str] = []
    attachment_tokens = 0
    for entry in attachment_list:
        if remaining <= 0:
            break
        tokens = estimate_tokens(entry)
        if tokens <= remaining:
            kept_attachments.append(entry)
            attachment_tokens += tokens
            remaining -= tokens
        else:
            trimmed = trim_text_to_tokens(entry, remaining, keep="head")
            if trimmed:
                kept_attachments.append(trimmed + "\n…[context trimmed to fit budget]…")
                attachment_tokens += estimate_tokens(kept_attachments[-1])
            break
    parts = [system, tools, *history_kept, *kept_attachments, user]
    prompt = "\n\n".join(part for part in parts if part)
    components = {
        "system": system_tokens,
        "tools": tools_tokens,
        "history": history_tokens,
        "attachments": attachment_tokens,
        "user": user_tokens,
    }
    final = with_prompt_estimate(budget, estimate_tokens(prompt), components)
    return prompt, {
        "budget": final.to_dict(),
        "trimmed_history": len(history_list) - len(history_kept),
        "trimmed_attachments": len(attachment_list) - len(kept_attachments),
    }
