import json
from pathlib import Path

import pytest

from aura.core.config import AppConfig, ConfigService
from aura.core.workspace import WorkspaceManager


class _FakeSecretStore:
    """In-memory stand-in for the OS keyring."""

    is_secure = True

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def set(self, provider: str, key: str) -> bool:
        self.values[provider] = key
        return True

    def get(self, provider: str) -> str | None:
        return self.values.get(provider)


def test_config_round_trip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    svc = ConfigService(cfg_path)
    svc.config.editor.font_size = 14
    svc.config.ai.provider = "ollama"
    svc.add_recent_workspace(str(tmp_path / "ws"))

    svc2 = ConfigService(cfg_path)
    loaded = svc2.load()
    assert loaded.editor.font_size == 14
    assert loaded.ai.provider == "ollama"
    assert loaded.recent_workspaces[0] == str(tmp_path / "ws")


def test_workspace_sandbox(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    inside = ws / "file.txt"
    inside.write_text("ok", encoding="utf-8")
    mgr = WorkspaceManager()
    mgr.open(ws)
    assert mgr.resolve("file.txt") == inside.resolve()
    assert mgr.is_within_workspace(inside)
    outside = tmp_path / "outside.txt"
    outside.write_text("no", encoding="utf-8")
    assert not mgr.is_within_workspace(outside)
    with pytest.raises(PermissionError):
        mgr.resolve(outside)


def test_app_config_defaults() -> None:
    cfg = AppConfig()
    assert cfg.theme == "kali"
    assert cfg.editor.tab_width == 4
    assert cfg.ai.temperature == 0.2


def test_legacy_unused_settings_are_ignored() -> None:
    cfg = AppConfig.model_validate(
        {
            "editor": {"show_minimap": True},
            "ai": {"context_length": 8192, "stream": False, "embed_enabled": True},
            "kilo": {"prefer_project_config": True},
        }
    )
    assert not hasattr(cfg.editor, "show_minimap")
    assert not hasattr(cfg.ai, "context_length")
    assert not hasattr(cfg.ai, "stream")
    assert not hasattr(cfg.ai, "embed_enabled")
    assert not hasattr(cfg.kilo, "prefer_project_config")


def test_api_key_migration_persists_sanitized_config(tmp_path: Path, monkeypatch) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        '{"ai": {"provider": "openai", "api_key": "AKIAIOSFODNN7EXAMPLE"}}',
        encoding="utf-8",
    )
    store = _FakeSecretStore()
    monkeypatch.setattr("aura.core.secrets.SecretStore", lambda: store)

    svc = ConfigService(cfg_path)
    loaded = svc.load()

    assert store.values["openai"] == "AKIAIOSFODNN7EXAMPLE"
    persisted = cfg_path.read_text(encoding="utf-8")
    assert "AKIAIOSFODNN7EXAMPLE" not in persisted
    assert json.loads(persisted)["ai"]["api_key"] == ""
    assert loaded.ai.api_key == ""


def test_config_save_is_atomic(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    svc = ConfigService(cfg_path)
    svc.config.editor.font_size = 15
    svc.save()

    assert json.loads(cfg_path.read_text(encoding="utf-8"))["editor"]["font_size"] == 15
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != "config.json"]
    assert leftovers == []


# -- Stage 02: services, task manager, hardware and agent coordination ------


def test_service_registry_orders_start_and_shutdown() -> None:
    from aura.core.service_registry import ServiceRegistry

    events: list[str] = []

    class Service:
        def __init__(self, name: str) -> None:
            self.name = name

        def start(self) -> None:
            events.append(f"start:{self.name}")

        def shutdown(self) -> None:
            events.append(f"stop:{self.name}")

    registry = ServiceRegistry()
    registry.register("one", Service("one"))
    registry.register("two", Service("two"))
    registry.start_all()
    assert registry.get("one") is registry.require("one")
    registry.shutdown_all()
    assert events == ["start:one", "start:two", "stop:two", "stop:one"]


def test_task_manager_tracks_completion_cancellation_and_cleanup() -> None:
    import threading

    from aura.core.task_manager import TaskManager

    manager = TaskManager(max_history=5)
    done = threading.Event()
    handle = manager.submit(
        "quick",
        lambda: "ok",
        kind="unit",
        on_done=lambda result: done.set() if result == "ok" else None,
    )
    assert manager.wait_all(2.0)
    assert handle.state == "completed"
    assert handle.result == "ok"
    assert done.wait(1.0)

    slow = manager.submit("slow", lambda task: (task.cancel_event.wait(2.0), "done")[1], kind="unit")
    assert slow.running
    assert slow.cancel() is True
    assert manager.wait_all(2.0)
    assert slow.state == "cancelled"
    manager.shutdown()
    assert manager.active_tasks() == []


def test_hardware_detects_windows_arm64_and_never_calls_adreno_cuda(monkeypatch) -> None:
    from aura.core import hardware

    monkeypatch.setattr(hardware.platform, "machine", lambda: "ARM64")
    monkeypatch.setattr(hardware.platform, "system", lambda: "Windows")
    monkeypatch.setattr(hardware, "_cpu_model", lambda machine="": "Qualcomm Snapdragon X")

    def fake_memory(snap):
        snap.ram_total_bytes = 16 * 1024**3
        snap.ram_available_bytes = 8 * 1024**3

    def fake_gpu(snap):
        snap.gpus = [
            {
                "name": "Qualcomm(R) Adreno(TM) X1-45 GPU",
                "vram_bytes": None,
                "vendor": "Qualcomm",
                "dedicated": False,
                "shared_memory": True,
            }
        ]
        snap.gpu_name = "Qualcomm(R) Adreno(TM) X1-45 GPU"
        snap.gpu_vendor = "Qualcomm"
        snap.gpu_vram_bytes = None
        snap.gpu_shared_memory = True

    monkeypatch.setattr(hardware, "_fill_memory", fake_memory)
    monkeypatch.setattr(hardware, "_fill_gpu", fake_gpu)
    snap = hardware.detect_hardware()
    assert snap.machine == "ARM64"
    assert snap.architecture == "arm64"
    assert snap.is_arm64 is True
    assert snap.is_windows_arm64 is True
    assert snap.cpu_model == "Qualcomm Snapdragon X"
    assert snap.gpu_vendor == "Qualcomm"
    assert snap.gpu_shared_memory is True
    assert snap.gpu_vram_bytes is None
    assert snap.acceleration != "cuda"
    assert snap.acceleration_capable is False
    assert any("CUDA" in note for note in snap.notes)


def test_hardware_architecture_helpers_and_wmi_zero_ram_is_unknown() -> None:
    from aura.core.hardware import (
        HardwareSnapshot,
        _architecture,
        _fill_acceleration,
        _is_arm64,
        _vendor_from_name,
        _windows_gpu_record,
    )

    assert _architecture("ARM64", "Windows") == "arm64"
    assert _architecture("x86_64", "Linux") == "x86_64"
    assert _is_arm64("aarch64", "Linux") is True
    assert _vendor_from_name("Qualcomm Adreno X1-45") == "Qualcomm"
    assert _vendor_from_name("NVIDIA GeForce RTX") == "NVIDIA"

    record = _windows_gpu_record(
        {"Name": "Qualcomm Adreno X1-45", "AdapterRAM": 0, "AdapterCompatibility": "Qualcomm"}
    )
    assert record is not None
    assert record["vendor"] == "Qualcomm"
    assert record["adapter_ram_bytes"] is None
    assert record["shared_memory"] is True
    assert record["vram_bytes"] is None

    snap = HardwareSnapshot(
        platform_system="Windows",
        machine="ARM64",
        is_arm64=True,
        is_windows_arm64=True,
        gpu_name="Qualcomm Adreno X1-45",
        gpu_vendor="Qualcomm",
        gpu_shared_memory=True,
    )
    _fill_acceleration(snap)
    assert snap.acceleration != "cuda"
    assert snap.acceleration_capable is False


def test_agent_coordinator_locks_files_for_active_task(tmp_path: Path) -> None:
    from aura.integrations.kilo_acp import ToolCallStart
    from aura.services.agent_coordinator import AgentCoordinator

    coord = AgentCoordinator()
    task = coord.register_task("task-1", cwd=str(tmp_path))
    assert coord.has_active_kilo_task()
    coord.note_acp_event(
        task.task_id,
        ToolCallStart(
            session_id="s1",
            tool_call_id="call-1",
            title="Edit file",
            raw_input={"path": "app.py"},
        ),
    )
    locked_file = tmp_path / "app.py"
    assert coord.is_locked(str(locked_file))

    coord.unregister_task(task.task_id)
    assert not coord.has_active_kilo_task()
    assert not coord.is_locked(str(locked_file))
    coord.shutdown()
