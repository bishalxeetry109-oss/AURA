from __future__ import annotations

import asyncio

import httpx
import pytest

from aura.ai.base import ChatMessage
from aura.ai.model_manager import ModelConnectionError, ModelManager
from aura.core.config import AppConfig


def test_ollama_connection_error_explains_how_to_recover() -> None:
    manager = ModelManager(AppConfig())

    class UnavailableProvider:
        async def chat(self, *_args, **_kwargs):
            if False:
                yield
            raise httpx.ConnectError("All connection attempts failed")

    manager.get_provider = lambda: UnavailableProvider()

    async def consume() -> None:
        async for _chunk in manager.chat([ChatMessage(role="user", content="hello")]):
            pass

    with pytest.raises(ModelConnectionError) as error:
        asyncio.run(consume())

    message = str(error.value)
    assert "127.0.0.1:11434" in message
    assert "ollama serve" in message


def test_single_active_model_is_used_for_every_role() -> None:
    config = AppConfig(ai={"provider": "ollama", "model_name": "qwen2.5-coder:7b"})
    mm = ModelManager(config)
    assert mm.get_model("coding_agent") == "qwen2.5-coder:7b"
    assert mm.get_model("fast_assistant") == "qwen2.5-coder:7b"
    assert mm.get_model("code_review") == "qwen2.5-coder:7b"



def _hardware_16gb() -> object:
    from aura.core.hardware import HardwareSnapshot

    return HardwareSnapshot(
        os="Windows",
        platform_system="Windows",
        machine="ARM64",
        architecture="arm64",
        is_arm64=True,
        is_windows_arm64=True,
        cpu_model="Qualcomm Snapdragon X",
        cpu_cores=8,
        ram_total_bytes=16 * 1024**3,
        ram_available_bytes=8 * 1024**3,
        disk_free_bytes=200 * 1024**3,
        gpus=[{"name": "Qualcomm Adreno X1-45", "vram_bytes": None, "vendor": "Qualcomm"}],
        gpu_name="Qualcomm Adreno X1-45",
        gpu_vendor="Qualcomm",
        gpu_shared_memory=True,
        acceleration="cpu-or-unknown",
    )


def test_model_catalog_estimates_memory_and_tiers() -> None:
    from aura.ai.model_catalog import CATALOG, estimate_model_memory_gb, parse_model_memory_gb

    by_id = {p.id: p for p in CATALOG}
    assert by_id["qwen2.5-coder:7b"].tier == "small"
    assert by_id["qwen2.5-coder:14b"].tier == "medium"
    assert by_id["qwen3-coder:30b"].tier == "large"
    assert by_id["qwen3-coder:30b"].estimated_memory_gb > by_id["qwen2.5-coder:7b"].estimated_memory_gb
    assert by_id["qwen2.5-coder:7b"].tool_calling_validated is False
    assert by_id["qwen3-coder:30b"].tool_calling_validated is False
    assert parse_model_memory_gb("qwen2.5-coder:7b") is not None
    assert parse_model_memory_gb("qwen2.5-coder:7b") < parse_model_memory_gb("qwen3-coder:30b")
    assert estimate_model_memory_gb(7.0, 16384, "Q8_0") > estimate_model_memory_gb(7.0, 16384, "Q4_K_M")


def test_16gb_recommendations_avoid_large_models_and_respect_availability() -> None:
    from aura.ai.model_manager import ModelManager
    from aura.core.config import AppConfig

    hw = _hardware_16gb()
    mgr = ModelManager(AppConfig())
    recs = mgr.recommend_models(hw, installed=["qwen2.5-coder:3b"])
    by_id = {r["id"]: r for r in recs}
    assert by_id["qwen3-coder:30b"]["fit_status"] == "too_heavy"
    assert by_id["devstral:24b"]["fit_status"] == "too_heavy"
    assert by_id["qwen2.5-coder:14b"]["fit_status"] == "too_heavy"
    assert by_id["qwen2.5-coder:7b"]["fit_status"] == "compatible"
    assert by_id["qwen2.5-coder:3b"]["fit_status"] == "compatible"
    # Installed models rank before download candidates.
    assert recs[0]["id"] == "qwen2.5-coder:3b"
    assert recs[0]["installed"] is True
    assert by_id["qwen2.5-coder:3b"]["availability"] == "installed"
    assert by_id["qwen3-coder:30b"]["auto_download_allowed"] is False
    assert by_id["qwen2.5-coder:7b"]["tool_calling_validated"] is False
    assert mgr.suggest_ollama_model(
        ["qwen3-coder:30b", "qwen2.5-coder:3b"], hardware=hw
    ) == "qwen2.5-coder:3b"


def test_model_recommendations_are_configurable() -> None:
    from aura.ai.model_catalog import recommend_profiles
    from aura.core.config import AppConfig
    from aura.core.hardware import HardwareSnapshot

    hw = HardwareSnapshot(
        os="Windows",
        platform_system="Windows",
        ram_total_bytes=32 * 1024**3,
        ram_available_bytes=24 * 1024**3,
        disk_free_bytes=300 * 1024**3,
    )
    cfg = AppConfig()
    cfg.ai.model_preference = "lightweight"
    recs = recommend_profiles(hw, config=cfg)
    by_id = {r["id"]: r for r in recs}
    assert by_id["qwen2.5-coder:1.5b"]["tier"] == "small"
    assert by_id["codestral:22b"]["tier"] == "large"

    limited = AppConfig()
    limited.ai.max_recommended_model_gb = 4.0
    limited_recs = {r["id"]: r for r in recommend_profiles(hw, config=limited)}
    assert limited_recs["qwen3-coder:30b"]["fit_status"] == "too_heavy"

    cfg.ai.auto_download_models = True
    auto = {r["id"]: r for r in recommend_profiles(hw, config=cfg)}
    assert auto["qwen2.5-coder:3b"]["auto_download_allowed"] is True
    assert auto["qwen3-coder:30b"]["auto_download_allowed"] is False


def test_model_manager_loading_and_availability_state() -> None:
    from aura.ai.model_manager import ModelManager
    from aura.core.config import AppConfig

    hw = _hardware_16gb()
    mgr = ModelManager(AppConfig())
    state = mgr.model_state(
        "qwen2.5-coder:3b",
        installed=["qwen2.5-coder:3b"],
        running_models=[{"name": "qwen2.5-coder:3b", "size_vram": 2 * 1024**3}],
        hardware=hw,
    )
    assert state.installed is True
    assert state.availability == "installed"
    assert state.loaded is True
    assert state.loading is False
    assert state.fit_status == "compatible"
    assert state.tool_calling_validated is False
    assert mgr.model_memory_estimate("qwen2.5-coder:3b") > 0


def test_cpu_only_suggestion_prefers_smaller_coder(monkeypatch) -> None:
    from aura.ai.model_manager import ModelManager
    from aura.core import hardware
    from aura.core.config import AppConfig

    monkeypatch.setattr(hardware, "platform_cpu_only", lambda: True)
    mgr = ModelManager(AppConfig())
    assert (
        mgr.suggest_ollama_model(
            ["qwen2.5-coder:7b", "qwen2.5-coder:3b", "qwen2.5-coder:1.5b"]
        )
        == "qwen2.5-coder:3b"
    )
