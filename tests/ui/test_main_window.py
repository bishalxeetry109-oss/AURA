import asyncio
import time
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
    QT_BINDING = "PySide6"
except Exception:
    try:
        import PyQt6  # noqa: F401
        QT_BINDING = "PyQt6"
    except Exception:
        pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.integrations.kilo_cli import KiloCLI, KiloStatus
from aura.storage.db import TaskRecord
from aura.ui.main_window import MainWindow
from aura.ui.qt import QMessageBox


def _isolated_state(tmp_path: Path) -> AppState:
    """Build an AppState whose storage and config live under ``tmp_path``.

    Without this, the window reads the real user database and the usage
    indicators show whatever previous sessions spent.
    """
    from aura.storage.db import Storage

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.storage = Storage(tmp_path / "state.db")
    state.initialize()
    # Keep the repo-rules autogen worker from writing AGENTS.md/.kilocode
    # files into fixture workspaces mid-test (flaky file counts).
    state.config_service.config.ai.repo_rules_autogen = False
    return state


def test_main_window_smoke(qapp, tmp_path: Path) -> None:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    win.show()
    qapp.processEvents()
    assert win.windowTitle().startswith("KALI IDE")
    assert win.editor_tabs.count() == 0
    win.close()


def test_provider_health_check_does_not_block_ui(qapp, tmp_path: Path) -> None:
    win = MainWindow(_isolated_state(tmp_path))

    class SlowModelManager:
        async def list_models(self):
            await asyncio.sleep(0.5)
            return ["test-model"]

    win.state.model_manager = SlowModelManager()
    started = time.monotonic()
    win._check_provider_health()
    elapsed = time.monotonic() - started

    # Must return long before the stub's 0.5s sleep finishes; the margin is
    # generous enough to absorb full-suite scheduling jitter.
    assert elapsed < 0.25
    assert win.health_chip.property("state") == "checking"

    # The worker shares the global QThreadPool, which can be saturated by
    # earlier tests in a full-suite run — allow generous headroom.
    deadline = time.monotonic() + 8
    while win._provider_health_worker is not None and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)

    assert win._provider_health_worker is None
    assert win.health_chip.property("state") == "healthy"
    assert "1 models available" in win.health_chip.toolTip()
    win.close()


def test_settings_workspace_saves_and_applies_preferences(qapp, tmp_path: Path) -> None:
    from aura.core.config import ConfigService

    state = _isolated_state(tmp_path)
    win = MainWindow(state)
    win._select_workspace("settings")
    assert win.workspace_stack.currentWidget() is win.settings_page

    win.settings_workspace.editor_font_size.setValue(15)
    win.settings_workspace.terminal_shell.setText("custom-shell")
    win.settings_workspace.permission_mode.setCurrentIndex(
        win.settings_workspace.permission_mode.findData("supervised")
    )
    win.settings_workspace.save_button.click()

    assert state.config_service.config.editor.font_size == 15
    assert state.config_service.config.terminal.shell == "custom-shell"
    assert state.config_service.config.approval.mode == "supervised"
    assert win.chat_panel.permission_combo.currentData() == "supervised"
    assert win.terminal._default_shell() == "custom-shell"
    assert ConfigService(state.config_service.path).load().editor.font_size == 15

    win._select_workspace("editor")
    assert win.workspace_stack.currentWidget() is win.editor_tabs
    win.close()


def test_open_file_and_save(qapp, tmp_path: Path) -> None:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    f = tmp_path / "hello.py"
    f.write_text("print('hi')\n", encoding="utf-8")
    win.editor_tabs.open_file(str(f))
    qapp.processEvents()
    editor = win.editor_tabs.current_editor()
    assert editor is not None
    assert "print('hi')" in editor.text()
    editor.set_text("print('changed')\n")
    assert win.editor_tabs.save_editor(editor)
    assert f.read_text(encoding="utf-8") == "print('changed')\n"
    win.close()


def test_external_agent_file_change_refreshes_clean_editor(qapp, tmp_path: Path) -> None:
    state = _isolated_state(tmp_path)
    win = MainWindow(state)
    target = tmp_path / "generated.py"
    target.write_text("before = True\n", encoding="utf-8")
    editor = win.editor_tabs.open_file(str(target))
    assert not editor.is_dirty()

    target.write_text("after = True\n", encoding="utf-8")
    win.chat_panel.run_finished.emit()
    qapp.processEvents()

    assert editor.text() == "after = True\n"
    win.close()


def test_kilo_auto_controls_are_opt_in(qapp, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        KiloCLI,
        "status",
        lambda self, timeout=15: KiloStatus(
            True, version="7.8.12", acp_supported=True
        ),
    )
    monkeypatch.setattr(KiloCLI, "free_models", lambda self, timeout=30: [])
    monkeypatch.setattr(KiloCLI, "available_models", lambda self, timeout=30: [])
    win = MainWindow(_isolated_state(tmp_path))

    assert not win.chat_panel.kilo_auto_approve.isHidden()
    assert not win.chat_panel.kilo_auto_approve.isChecked()
    assert win.chat_panel.kilo_mode_combo.isHidden()
    discovery = win.chat_panel._kilo_discovery_worker
    assert discovery is not None
    assert discovery.wait(2000)
    qapp.processEvents()
    win.close()


def test_kilo_discovery_selects_available_local_ollama_model(
    qapp, tmp_path: Path
) -> None:
    win = MainWindow(_isolated_state(tmp_path))
    cfg = win.state.config_service.config
    cfg.ai.model_name = ""
    cfg.ai.model_path = ""

    win.chat_panel._on_kilo_discovery_complete(
        KiloStatus(True, version="7.8.12", acp_supported=True),
        [],
        ["ollama/qwen2.5-coder:3b"],
        "",
    )

    assert win.chat_panel.kilo_model.currentData() == "ollama/qwen2.5-coder:3b"
    assert win.chat_panel.kilo_model.currentText() == (
        "Local Ollama · qwen2.5-coder:3b"
    )
    win.close()


def test_selecting_local_ollama_model_replaces_remote_provider_url(
    qapp, tmp_path: Path
) -> None:
    win = MainWindow(_isolated_state(tmp_path))
    cfg = win.state.config_service.config
    cfg.ai.provider = "openai"
    cfg.ai.base_url = "https://api.openai.com/v1"
    win.state.initialize = lambda: None

    win._on_local_model_selected("qwen2.5-coder:3b")

    assert cfg.ai.provider == "ollama"
    assert cfg.ai.base_url == "http://127.0.0.1:11434"
    assert cfg.ai.model_name == "qwen2.5-coder:3b"
    win.close()


def test_declining_kilo_legacy_mode_does_not_create_running_task(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    win = MainWindow(_isolated_state(tmp_path))
    win.open_workspace(str(tmp_path))
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda *args, **kwargs: QMessageBox.StandardButton.No,
    )

    win.chat_panel._start_kilo_task(
        "inspect this project",
        KiloStatus(True, version="7.8.12", acp_supported=False),
    )

    assert win.state.storage.list_tasks() == []
    assert win.chat_panel._kilo_task_id == ""
    win.close()


def test_kilo_acp_startup_failure_finalizes_task(qapp, tmp_path: Path, monkeypatch) -> None:
    state = _isolated_state(tmp_path)
    win = MainWindow(state)
    win.open_workspace(str(tmp_path))
    panel = win.chat_panel
    monkeypatch.setattr(panel, "_ensure_kilo_ollama_config", lambda *_args: "")
    monkeypatch.setattr(panel._change_tracker, "finalize_task", lambda *_args, **_kwargs: [])

    class BrokenACPClient:
        connected = False
        initialized = False
        capabilities = None

        def connect(self, _cwd: str) -> None:
            self.connected = True

        def initialize(self) -> None:
            raise RuntimeError("ACP handshake failed")

        def shutdown(self) -> None:
            return

    monkeypatch.setattr(
        "aura.ui.widgets.chat_panel.KiloACPClient", BrokenACPClient
    )
    panel._start_kilo_task(
        "inspect this project",
        KiloStatus(True, version="7.8.12", acp_supported=True),
    )

    task = state.storage.load_task(panel._kilo_task_id)
    assert task is not None
    assert task.state == "failed"
    assert "ACP handshake failed" in task.failure_reason
    assert not panel._timer.isActive()
    assert panel.send_btn.isEnabled()
    assert panel.cancel_btn.isHidden()
    win.close()


def test_send_during_ollama_probe_queues_and_runs_after_probe_failure(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    win = MainWindow(_isolated_state(tmp_path))
    panel = win.chat_panel
    panel._kilo_ollama_probe_pending = True
    panel._kilo_ollama_probe_payload = (
        "first prompt",
        KiloStatus(True, version="7.8.12", acp_supported=True),
        "first prompt",
        None,
    )
    panel.input.setPlainText("second prompt")
    routed: list[tuple[str, str]] = []
    monkeypatch.setattr(
        panel,
        "_route_prompt",
        lambda text, full_prompt, **_kwargs: routed.append((text, full_prompt)),
    )

    panel.send_message()
    assert len(panel._kilo_queue) == 1
    panel._on_ollama_probe_done("missing-model", set())

    assert routed == [("second prompt", "second prompt")]
    assert panel._kilo_queue == []
    win.close()


def test_kilo_failed_changes_keep_failed_task_state(qapp, tmp_path: Path, monkeypatch) -> None:
    state = _isolated_state(tmp_path)
    win = MainWindow(state)
    win.open_workspace(str(tmp_path))
    task = TaskRecord(
        id="failed-kilo-task",
        session_id=win.chat_panel._ensure_ide_session(tmp_path),
        workspace_root=str(tmp_path),
        title="Fail this task",
        state="running",
        mode="kilo",
    )
    state.storage.save_task(task)
    win.chat_panel._kilo_task_id = task.id
    monkeypatch.setattr(
        win.chat_panel._change_tracker,
        "finalize_task",
        lambda *args, **kwargs: [],
    )

    win.chat_panel._finalize_kilo_changes("failed", "ACP connection lost")

    saved = state.storage.load_task(task.id)
    assert saved is not None
    assert saved.state == "failed"
    assert saved.failure_reason == "ACP connection lost"
    win.close()


def test_agent_error_marks_timeline_failed_not_completed(qapp, tmp_path: Path) -> None:
    win = MainWindow(_isolated_state(tmp_path))
    panel = win.chat_panel

    panel._on_kilo_failed("KiloACPError: Cannot connect to Ollama")

    assert panel.task_state.text() == "Failed"
    assert win.activity_panel._rows[-1][1] == "fail"
    assert all(state != "done" for _, state in win.activity_panel._rows)
    win.close()


def test_open_workspace(qapp, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.txt").write_text("a", encoding="utf-8")
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    state.config_service.config.ai.repo_rules_autogen = False
    win = MainWindow(state)
    win.open_workspace(str(ws))
    qapp.processEvents()
    assert state.workspace.root == ws.resolve()
    win.close()


# --------------------------------------------------------------------------
# Token usage indicator
# --------------------------------------------------------------------------
def test_usage_indicator_starts_at_zero(qapp, tmp_path: Path) -> None:
    state = _isolated_state(tmp_path)
    win = MainWindow(state)
    qapp.processEvents()
    assert win.usage_label.text() == "0 tok"
    assert win.cost_label.text() == "\u2014", "an empty session must not claim $0.00"
    # isVisible() is always False for a child of a never-shown window, so assert
    # on the explicit hidden state we control instead.
    assert win.budget_label.isHidden() is True
    win.close()


def test_usage_indicator_reflects_recorded_rows(qapp, tmp_path: Path) -> None:
    from aura.storage.db import UsageRecord

    state = _isolated_state(tmp_path)
    win = MainWindow(state)

    state.storage.record_usage(
        UsageRecord(
            provider="openai",
            model="gpt-4o",
            input_tokens=1200,
            output_tokens=300,
            source="provider",
            estimated_cost=0.006,
            session_id=state.usage_tracker.session_id,
        )
    )
    win.refresh_usage_indicator()
    qapp.processEvents()

    assert win.usage_label.text() == "1.5k tok"
    assert win.cost_label.text().startswith("$0.006")
    assert "Input: 1,200" in win.usage_label.toolTip()
    win.close()


def test_usage_indicator_shows_dash_for_unpriced_model(qapp, tmp_path: Path) -> None:
    """The critical honesty check, verified at the UI layer."""
    from aura.storage.db import UsageRecord

    state = _isolated_state(tmp_path)
    win = MainWindow(state)

    state.storage.record_usage(
        UsageRecord(
            provider="custom",
            model="brand-new-model",
            input_tokens=500,
            output_tokens=100,
            source="provider",
            estimated_cost=None,
            session_id=state.usage_tracker.session_id,
        )
    )
    win.refresh_usage_indicator()
    qapp.processEvents()

    assert win.usage_label.text() == "600 tok"
    assert win.cost_label.text() == "\u2014"
    assert "$0.00" not in win.cost_label.text()
    win.close()


def test_usage_indicator_flags_budget_overflow(qapp, tmp_path: Path) -> None:
    from aura.storage.db import UsageRecord

    state = _isolated_state(tmp_path)
    state.usage_tracker.budget_usd = 0.01
    win = MainWindow(state)

    state.storage.record_usage(
        UsageRecord(
            provider="openai",
            model="gpt-4o",
            input_tokens=1_000_000,
            output_tokens=0,
            source="provider",
            estimated_cost=2.50,
            session_id=state.usage_tracker.session_id,
        )
    )
    win.refresh_usage_indicator()
    qapp.processEvents()

    assert win.budget_label.isHidden() is False
    assert "over" in win.budget_label.text()
    win.close()
