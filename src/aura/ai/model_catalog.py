"""Curated local-model catalog and hardware-fit heuristics.

This catalog is intentionally conservative. It never claims a model is
agent-validated unless a real validation record says so, never recommends a
model that would starve Windows/KALI of RAM, and never treats an unknown GPU as
CUDA-capable.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from aura.core.hardware import HardwareSnapshot

# Rough memory per billion parameters for common Ollama quantizations (GB).
_QUANT_BYTES_PER_PARAM = {
    "q2_k": 0.36,
    "q3_k_m": 0.49,
    "q4_0": 0.56,
    "q4_k_m": 0.62,
    "q5_k_m": 0.75,
    "q6_k": 0.87,
    "q8_0": 1.06,
    "fp16": 2.0,
}
_DEFAULT_SYSTEM_RESERVE_GB = 6.0  # Windows/desktop + KALI working headroom
_SMALL_MAX_B = 8.0
_MEDIUM_MAX_B = 16.0


def model_tier(parameter_billions: float | None) -> str:
    if parameter_billions is None:
        return "unknown"
    if parameter_billions <= _SMALL_MAX_B:
        return "small"
    if parameter_billions <= _MEDIUM_MAX_B:
        return "medium"
    return "large"


def estimate_model_memory_gb(
    parameter_billions: float | None,
    context_length: int = 16384,
    quantization: str = "Q4_K_M",
) -> float | None:
    """Conservative runtime memory estimate (weights + KV cache overhead)."""
    if parameter_billions is None:
        return None
    quant = (quantization or "Q4_K_M").lower()
    bytes_per_param = _QUANT_BYTES_PER_PARAM.get(quant, 0.62)
    weights = max(0.1, parameter_billions * bytes_per_param)
    context_gb = max(0.15, (context_length / 32768.0) * 1.0) if context_length else 0.2
    return round(weights + context_gb, 2)



@dataclass(frozen=True)
class ModelProfile:
    id: str
    label: str
    family: str
    parameter_billions: float | None
    disk_gb: float | None
    ram_gb_min: float | None
    vram_gb_min: float | None
    context_length: int
    output_limit: int
    tool_calling: str  # unknown/candidate/validated/limited/none
    intended_use: str
    notes: str
    recommended_roles: tuple[str, ...]
    default: bool = False
    tier: str = ""
    quantization: str = "Q4_K_M"
    estimated_memory_gb: float | None = None
    tool_calling_validated: bool = False
    download_size_gb: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.tier:
            object.__setattr__(self, "tier", model_tier(self.parameter_billions))
        if self.estimated_memory_gb is None:
            object.__setattr__(
                self,
                "estimated_memory_gb",
                estimate_model_memory_gb(self.parameter_billions, self.context_length, self.quantization),
            )
        if self.download_size_gb is None:
            object.__setattr__(self, "download_size_gb", self.disk_gb)
        object.__setattr__(
            self,
            "tool_calling_validated",
            bool(self.tool_calling_validated or self.tool_calling == "validated"),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


CATALOG: list[ModelProfile] = [
    ModelProfile(
        id="qwen3-coder:30b",
        label="Qwen3 Coder 30B (Kilo recommended)",
        family="qwen3-coder",
        parameter_billions=30.0,
        disk_gb=18.0,
        ram_gb_min=32.0,
        vram_gb_min=24.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="candidate",
        intended_use="Primary coding agent candidate for large repos and tool use.",
        notes=(
            "Kilo docs recommend this model. Large download; tool calling can still fail on some prompts. "
            "Verify on this machine before defaulting."
        ),
        recommended_roles=("coding_agent", "code_review"),
        default=False,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="devstral:24b",
        label="Devstral 24B (alternative)",
        family="devstral",
        parameter_billions=24.0,
        disk_gb=14.0,
        ram_gb_min=32.0,
        vram_gb_min=20.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="candidate",
        intended_use="Alternative coding-agent candidate.",
        notes="Kilo docs mention as alternative. Large download; validate tool use before relying on it.",
        recommended_roles=("coding_agent",),
        default=False,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="qwen3:4b",
        label="Qwen3 4B (tool-calling candidate)",
        family="qwen3",
        parameter_billions=4.0,
        disk_gb=2.6,
        ram_gb_min=8.0,
        vram_gb_min=4.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="candidate",
        intended_use="Small tool-native Qwen3 candidate for constrained local agent tasks.",
        notes=(
            "Qwen3 supports structured tool calling upstream; Ollama/Kilo compatibility "
            "must be verified with the Stage 05.5 evaluation harness before use."
        ),
        recommended_roles=("coding_agent", "fast_assistant"),
        default=False,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="qwen2.5-coder:14b",
        label="Qwen2.5 Coder 14B",
        family="qwen2.5-coder",
        parameter_billions=14.0,
        disk_gb=9.0,
        ram_gb_min=20.0,
        vram_gb_min=12.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="candidate",
        intended_use="Strong mid-size local coding agent for 16-24GB VRAM systems.",
        notes="Sweet spot between 7B and 30B for multi-file refactors and tool calling.",
        recommended_roles=("coding_agent", "code_review"),
        default=False,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="qwen2.5-coder:7b",
        label="Qwen2.5 Coder 7B",
        family="qwen2.5-coder",
        parameter_billions=7.0,
        disk_gb=5.0,
        ram_gb_min=16.0,
        vram_gb_min=8.0,
        context_length=16384,
        output_limit=4096,
        tool_calling="limited",
        intended_use="Balanced local coding model for constrained hardware.",
        notes="More practical on 16GB machines, but agent/tool reliability must be tested.",
        recommended_roles=("coding_agent", "fast_assistant"),
        default=True,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="qwen2.5-coder:3b",
        label="Qwen2.5 Coder 3B",
        family="qwen2.5-coder",
        parameter_billions=3.0,
        disk_gb=2.5,
        ram_gb_min=8.0,
        vram_gb_min=4.0,
        context_length=16384,
        output_limit=4096,
        tool_calling="limited",
        intended_use="Lightweight local assistant for small edits and explanations.",
        notes="Fast/lightweight; not reliable for complex multi-tool agent workflows.",
        recommended_roles=("fast_assistant", "prompt_enhancement"),
        default=False,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="qwen2.5-coder:1.5b",
        label="Qwen2.5 Coder 1.5B (ultra-fast)",
        family="qwen2.5-coder",
        parameter_billions=1.5,
        disk_gb=1.1,
        ram_gb_min=4.0,
        vram_gb_min=2.0,
        context_length=8192,
        output_limit=2048,
        tool_calling="limited",
        intended_use="Ultra-fast prompt enhancement, quick inline explanations, and CPU fallback.",
        notes="Minimal footprint; best for prompt enhancement and fast Q&A.",
        recommended_roles=("prompt_enhancement", "fast_assistant"),
        default=False,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="codestral:22b",
        label="Codestral 22B",
        family="codestral",
        parameter_billions=22.0,
        disk_gb=13.0,
        ram_gb_min=24.0,
        vram_gb_min=16.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="candidate",
        intended_use="High-quality code generation, review, and documentation.",
        notes="Strong code completion and refactoring quality; validate tool calls locally.",
        recommended_roles=("code_review", "documentation"),
        default=False,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="deepseek-r1:8b",
        label="DeepSeek R1 8B (reasoning)",
        family="deepseek-r1",
        parameter_billions=8.0,
        disk_gb=5.0,
        ram_gb_min=16.0,
        vram_gb_min=8.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="limited",
        intended_use="Local architecture planning, debugging analysis, and code review.",
        notes="Reasoning-oriented model; great for Plan/Ask/Code Review.",
        recommended_roles=("code_review", "documentation"),
        default=False,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="llama3.2:3b",
        label="Llama 3.2 3B",
        family="llama3.2",
        parameter_billions=3.0,
        disk_gb=2.0,
        ram_gb_min=8.0,
        vram_gb_min=4.0,
        context_length=128000,
        output_limit=4096,
        tool_calling="limited",
        intended_use="Lightweight general assistant.",
        notes="General-purpose small model; coding-agent tool use is not guaranteed.",
        recommended_roles=("fast_assistant", "documentation"),
        default=False,
        quantization="Q4_K_M",
    ),
    ModelProfile(
        id="nomic-embed-text",
        label="Nomic Embed Text (embeddings)",
        family="nomic-bert",
        parameter_billions=0.14,
        disk_gb=0.3,
        ram_gb_min=2.0,
        vram_gb_min=1.0,
        context_length=8192,
        output_limit=0,
        tool_calling="none",
        intended_use="Local semantic embeddings for codebase search and indexing.",
        notes="Dedicated embedding model (/api/embed); not for chat completion.",
        recommended_roles=("documentation",),
        default=False,
        quantization="FP16",
    ),
]


def installation_plan(model_id: str) -> dict[str, Any]:
    """Return the explicit, non-executing installation plan for a model id."""
    clean = str(model_id or "").strip().removeprefix("ollama/").strip()
    profile = next((item for item in CATALOG if item.id == clean), None)
    estimated = (
        profile.estimated_memory_gb
        if profile is not None
        else parse_model_memory_gb(clean)
    )
    download = (
        profile.download_size_gb
        if profile is not None
        else None
    )
    return {
        "model_id": clean,
        "installed": False,
        "download_gb": download,
        "estimated_memory_gb": estimated,
        "ram_gb_min": profile.ram_gb_min if profile is not None else None,
        "command": f"ollama pull {clean}" if clean else "",
        "requires_approval": True,
        "auto_download": False,
    }


def parse_model_memory_gb(model_id: str) -> float | None:
    """Estimate memory for an arbitrary Ollama model id/tag."""
    clean = (model_id or "").strip().removeprefix("ollama/").lower()
    match = re.search(r"(\d+(?:\.\d+)?)b", clean)
    if not match:
        return None
    billions = float(match.group(1))
    quant = "Q4_K_M"
    for candidate in _QUANT_BYTES_PER_PARAM:
        if candidate in clean:
            quant = candidate
            break
    context = default_context_for(clean)
    return estimate_model_memory_gb(billions, context, quant)


def default_context_for(model_id: str) -> int:
    """Recommended num_ctx for a model id (``ollama/`` prefix allowed).

    Sized for CPU/local-first machines: KV-cache prefill cost grows with
    context, so small models get 8k/16k instead of a blanket 32k. Catalog
    profiles win; unknown ids fall back to parameter count in the tag.
    """
    clean = (model_id or "").strip().removeprefix("ollama/").lower()
    if "embed" in clean:
        return 8192
    for profile in CATALOG:
        if profile.id == clean:
            return profile.context_length
    match = re.search(r"(\d+(?:\.\d+)?)b", clean)
    billions = float(match.group(1)) if match else None
    if billions is not None and billions <= 2:
        return 8192
    if billions is not None and billions <= 8:
        return 16384
    return 32768


def _config_value(config: Any, name: str, default: Any) -> Any:
    if config is None:
        return default
    ai = getattr(config, "ai", config)
    value = getattr(ai, name, default)
    return default if value is None else value


def system_reserve_gb(hardware: HardwareSnapshot, config: Any = None) -> float:
    configured = _config_value(config, "os_ram_reserve_gb", None)
    if configured is not None:
        try:
            return max(2.0, float(configured))
        except Exception:
            pass
    reserve = _DEFAULT_SYSTEM_RESERVE_GB
    if str(hardware.platform_system or "").lower() == "windows":
        reserve = max(reserve, 6.0)
    return reserve


def available_model_budget_gb(hardware: HardwareSnapshot, config: Any = None) -> float | None:
    """Memory usable by a local model without starving Windows and KALI."""
    total = hardware.ram_total_bytes / (1024 ** 3) if hardware.ram_total_bytes else None
    if total is None:
        return None
    budget = total - system_reserve_gb(hardware, config)
    available = hardware.ram_available_bytes / (1024 ** 3) if hardware.ram_available_bytes else None
    if available is not None:
        budget = min(budget, available)
    return max(0.0, budget)


def is_installed(model_id: str, installed: list[str] | tuple[str, ...] | set[str] | None) -> bool:
    if not installed:
        return False
    wanted = (model_id or "").strip().lower().removeprefix("ollama/")
    for name in installed:
        clean = str(name or "").strip().lower().removeprefix("ollama/")
        if clean == wanted:
            return True
        # Untagged names are a wildcard match; distinct tags are distinct models.
        if ":" not in clean and clean == wanted.split(":")[0]:
            return True
        if ":" not in wanted and clean.split(":")[0] == wanted:
            return True
    return False


def fits_hardware(
    profile: ModelProfile,
    hardware: HardwareSnapshot,
    *,
    config: Any = None,
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    status = "compatible"
    estimated = profile.estimated_memory_gb
    budget = available_model_budget_gb(hardware, config)
    if hardware.ram_total_bytes is None or budget is None:
        status = "unknown"
        reasons.append("RAM unknown")
    elif estimated is not None and estimated > budget:
        status = "too_heavy"
        reasons.append(
            f"Needs ~{estimated:.1f} GB model memory; only ~{budget:.1f} GB safely available "
            f"after reserving {system_reserve_gb(hardware, config):.0f} GB for Windows and KALI"
        )
    elif profile.ram_gb_min and hardware.ram_total_bytes / (1024 ** 3) < min(profile.ram_gb_min, 4.0):
        status = "too_heavy"
        reasons.append(
            f"Below minimum system RAM ({profile.ram_gb_min:.0f} GB needed; "
            f"detected {hardware.ram_total_bytes / (1024 ** 3):.1f} GB)"
        )
    disk_gb = hardware.disk_free_bytes / (1024 ** 3) if hardware.disk_free_bytes else None
    if disk_gb is None:
        if status == "compatible":
            status = "unknown"
        reasons.append("Disk space unknown")
    elif profile.disk_gb and disk_gb < profile.disk_gb + 5:
        status = "too_heavy" if status == "compatible" else status
        reasons.append(f"Needs ~{profile.disk_gb:.0f} GB download + headroom; {disk_gb:.1f} GB free")
    vram_gb = hardware.gpu_vram_bytes / (1024 ** 3) if hardware.gpu_vram_bytes else None
    if profile.vram_gb_min and vram_gb is not None and vram_gb < profile.vram_gb_min:
        reasons.append(
            f"GPU VRAM {vram_gb:.1f} GB is below preferred {profile.vram_gb_min:.0f} GB; CPU/offload may be slow"
        )
    elif profile.vram_gb_min and vram_gb is None:
        if hardware.gpu_shared_memory:
            reasons.append("Shared-memory GPU; model will run through CPU/system RAM")
        else:
            reasons.append("GPU VRAM unknown; CPU/offload performance may be slow")
    return status, reasons


def _preference(config: Any) -> str:
    value = str(_config_value(config, "model_preference", "auto") or "auto").lower()
    return value if value in {"auto", "lightweight", "balanced", "quality"} else "auto"


def _preference_rank(profile: ModelProfile, preference: str, budget: float | None) -> int:
    """Lower is preferred. Small models win on constrained machines."""
    if preference == "lightweight":
        return {"small": 0, "medium": 1, "large": 2}.get(profile.tier, 3)
    if preference == "quality":
        return {"large": 0, "medium": 1, "small": 2}.get(profile.tier, 3)
    if preference == "balanced":
        return {"medium": 0, "small": 1, "large": 2}.get(profile.tier, 3)
    # auto: match tier to available budget
    if budget is not None:
        if budget < 7.0:
            order = {"small": 0, "medium": 1, "large": 2}
        elif budget < 14.0:
            order = {"small": 0, "medium": 1, "large": 2}
        else:
            order = {"medium": 0, "small": 1, "large": 2}
        return order.get(profile.tier, 3)
    return {"small": 0, "medium": 1, "large": 2}.get(profile.tier, 3)


def recommend_profiles(
    hardware: HardwareSnapshot,
    *,
    config: Any = None,
    installed_models: list[str] | tuple[str, ...] | set[str] | None = None,
) -> list[dict[str, Any]]:
    budget = available_model_budget_gb(hardware, config)
    preference = _preference(config)
    max_download = _config_value(config, "max_recommended_model_gb", None)
    out: list[dict[str, Any]] = []
    for profile in CATALOG:
        status, reasons = fits_hardware(profile, hardware, config=config)
        if max_download is not None and profile.disk_gb and profile.disk_gb > float(max_download):
            if status == "compatible":
                status = "too_heavy"
            reasons.append(
                f"Download exceeds configured limit ({profile.disk_gb:.1f} GB > {float(max_download):.1f} GB)"
            )
        installed = is_installed(profile.id, installed_models)
        availability = (
            "installed"
            if installed
            else ("available_to_download" if status != "too_heavy" else "not_recommended")
        )
        if installed_models:
            if not installed and status == "compatible":
                reasons.append("Not installed; download only if you need it")
        out.append(
            {
                **profile.to_dict(),
                "fit_status": status,
                "fit_reasons": reasons,
                "installed": installed,
                "availability": availability,
                "estimated_memory_gb": profile.estimated_memory_gb,
                "tier": profile.tier,
                "tool_calling_validated": profile.tool_calling_validated,
                "tool_calling_status": (
                    "validated" if profile.tool_calling_validated else profile.tool_calling
                ),
                "preferred": status == "compatible"
                and profile.tier in {"small", "medium"}
                and profile.tool_calling != "none",
                "auto_download_allowed": bool(
                    _config_value(config, "auto_download_models", False)
                    and status == "compatible"
                    and profile.tier == "small"
                ),
            }
        )
    rank = {"compatible": 0, "unknown": 1, "too_heavy": 2}
    out.sort(
        key=lambda item: (
            rank.get(item["fit_status"], 9),
            0 if item.get("installed") else 1,
            _preference_rank(
                next(p for p in CATALOG if p.id == item["id"]), preference, budget
            ),
            0 if item.get("default") else 1,
            item.get("estimated_memory_gb") or 0,
        )
    )
    return out
