from pathlib import Path

from aura.integrations.kilo_config import KiloConfigManager, default_project_config_path
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.chat_workers import KiloWorker


def test_kilo_session_ready_signal_reaches_panel(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    worker = KiloWorker(client=None, prompt="", model="", cwd="")

    worker.session_ready.connect(panel._on_kilo_session_ready)
    worker.session_ready.emit("session-1", "7.8.40", {})

    assert panel._kilo_session_id == "session-1"


def test_ensure_kilo_ollama_config_accepts_registered_model(
    qapp, app_state, tmp_path: Path
) -> None:
    panel = ChatPanel(app_state)
    root = tmp_path
    config_path = default_project_config_path(root)
    manager = KiloConfigManager(config_path)
    manager.ensure_local_ollama(
        model="qwen2.5-coder:3b",
        small_model="qwen2.5-coder:3b",
        base_url=panel._ollama_v1_base_url(),
        context=16384,
        output=8192,
        tool_call=True,
        keep_alive="30m",
        allow_sidecar_for_jsonc=config_path.suffix.lower() == ".jsonc",
    )
    manager.ensure_local_ollama(
        model="qwen2.5-coder:7b",
        small_model="qwen2.5-coder:7b",
        base_url=panel._ollama_v1_base_url(),
        context=16384,
        output=8192,
        tool_call=True,
        keep_alive="30m",
        allow_sidecar_for_jsonc=config_path.suffix.lower() == ".jsonc",
    )

    # Default model in the config is 3b, but 7b is registered with the same
    # base URL, so ACP can resolve it and no warning should be shown.
    assert panel._ensure_kilo_ollama_config(root, "ollama/qwen2.5-coder:7b") == ""


def test_write_kilo_ollama_config_registers_local_model(
    qapp, app_state, tmp_path: Path
) -> None:
    panel = ChatPanel(app_state)

    assert panel._ensure_kilo_ollama_config(tmp_path, "ollama/qwen2.5-coder:7b")
    assert panel._write_kilo_ollama_config(tmp_path, "ollama/qwen2.5-coder:7b")
    assert panel._ensure_kilo_ollama_config(tmp_path, "ollama/qwen2.5-coder:7b") == ""


def test_kilo_mixins_are_composed_without_duplicate_definitions() -> None:
    from aura.ui.widgets.chat_panel_kilo_session import ChatPanelKiloSessionMixin

    assert ChatPanel._start_kilo_discovery is ChatPanelKiloSessionMixin._start_kilo_discovery
    assert ChatPanel.fork_kilo_session is ChatPanelKiloSessionMixin.fork_kilo_session


class _FakeACPClient:
    connected = True
    initialized = True
    auth_status = "authenticated"
    on_event = None
    on_permission = None

    def __init__(self, calls: list[tuple[str, int]] | None = None) -> None:
        self.calls = calls if calls is not None else []

    def get_capabilities(self):
        return type(
            "Caps",
            (),
            {
                "runtime_version": "test",
                "protocol_version": "1",
                "auth_status": False,
                "auth_methods": [],
            },
        )()

    def create_session(self, cwd):
        return {"sessionId": "s1"}

    def send_prompt(self, session_id, prompt, **kwargs):
        import threading

        self.calls.append(("run", threading.get_ident()))
        return type(
            "Result",
            (),
            {"exit_code": 0, "session_id": session_id, "stop_reason": "end_turn"},
        )()


def test_kilo_worker_runs_prepare_baseline_off_gui_thread_before_runner(qapp) -> None:
    import threading

    calls: list[tuple[str, int]] = []
    main_ident = threading.get_ident()
    client = _FakeACPClient(calls)

    worker = KiloWorker(
        client=client,
        prompt="p",
        model="",
        cwd="",
        prepare_baseline=lambda: calls.append(("baseline", threading.get_ident())),
    )
    worker.start()
    assert worker.wait(5)
    assert [name for name, _ in calls] == ["baseline", "run"]
    assert all(ident != main_ident for _, ident in calls)


def test_kilo_worker_skips_prepare_baseline_when_cancelled(qapp) -> None:
    calls: list[str] = []

    worker = KiloWorker(
        client=_FakeACPClient(),
        prompt="p",
        model="",
        cwd="",
        prepare_baseline=lambda: calls.append("baseline"),
    )
    worker._cancelled = True
    worker.run()
    assert calls == []


def test_write_kilo_ollama_config_bounds_tool_output(
    qapp, app_state, tmp_path: Path
) -> None:
    import json

    panel = ChatPanel(app_state)
    panel._write_kilo_ollama_config(tmp_path, "ollama/qwen2.5-coder:7b")
    data = json.loads(default_project_config_path(tmp_path).read_text(encoding="utf-8"))
    assert data["tool_output"] == {"max_lines": 80, "max_bytes": 4000}
