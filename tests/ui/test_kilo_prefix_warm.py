"""Kilo prefix warm: populate Ollama's KV cache before the first user turn."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.kilo_cli import KiloStatus
from aura.ui.qt import QObject, Signal
from aura.ui.widgets import chat_panel_kilo_session
from aura.ui.widgets.chat_panel import ChatPanel


class _FakeClient:
    initialized = True
    on_event = None
    on_permission = None

    def shutdown(self) -> None:
        pass


class _FakeWarm(QObject):
    finished = Signal()

    def __init__(self, client, cwd, model, mode="", parent=None):
        super().__init__(parent)
        self.args = (client, cwd, model, mode)
        self.started = False

    def start(self) -> None:
        self.started = True

    def isRunning(self) -> bool:  # noqa: N802 (QThread-style API)
        return self.started


def _ready_panel(qapp, app_state, monkeypatch, model: str = "ollama/granite4.1:3b"):
    panel = ChatPanel(app_state)
    panel._kilo_prewarm_force = True
    monkeypatch.setattr(panel, "_routed_kilo_model_id", lambda: model)
    panel._kilo_acp_client = _FakeClient()
    return panel


def test_prefix_warm_starts_once_for_idle_local_model(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[_FakeWarm] = []

    class _Warm(_FakeWarm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(chat_panel_kilo_session, "_KiloPrefixWarmWorker", _Warm)
    panel = _ready_panel(qapp, app_state, monkeypatch)

    panel._maybe_start_kilo_prefix_warm()

    assert len(created) == 1
    assert created[0].args[2] == "ollama/granite4.1:3b"
    assert panel._kilo_prefix_warm_worker is created[0]
    assert panel._kilo_prefix_warm_model == "ollama/granite4.1:3b"
    panel._maybe_start_kilo_prefix_warm()
    assert len(created) == 1
    panel.close()


def test_prefix_warm_skipped_for_non_local_model(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[_FakeWarm] = []

    class _Warm(_FakeWarm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(chat_panel_kilo_session, "_KiloPrefixWarmWorker", _Warm)
    panel = _ready_panel(qapp, app_state, monkeypatch, model="kilo/gpt-4o")

    panel._maybe_start_kilo_prefix_warm()

    assert created == []
    assert getattr(panel, "_kilo_prefix_warm_worker", None) is None
    panel.close()


def test_prefix_warm_skipped_while_a_turn_is_running(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[_FakeWarm] = []

    class _Warm(_FakeWarm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(chat_panel_kilo_session, "_KiloPrefixWarmWorker", _Warm)
    panel = _ready_panel(qapp, app_state, monkeypatch)
    monkeypatch.setattr(panel, "is_running", lambda: True)

    panel._maybe_start_kilo_prefix_warm()

    assert created == []
    panel.close()


def test_send_waits_for_the_warm_then_resumes(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = _ready_panel(qapp, app_state, monkeypatch)

    class _RunningWarm:
        def isRunning(self) -> bool:  # noqa: N802
            return True

    panel._kilo_prefix_warm_worker = _RunningWarm()
    status = KiloStatus(available=True, path="kilo", version="test", acp_supported=True)

    panel._start_kilo_task("hello", status, display_title="hello")

    assert panel._kilo_prefix_warm_pending is not None
    assert getattr(panel, "_kilo_worker", None) is None

    calls: list[tuple] = []
    monkeypatch.setattr(panel, "_start_kilo_task", lambda *a, **k: calls.append((a, k)))
    panel._on_kilo_prefix_warm_finished()

    assert panel._kilo_prefix_warm_worker is None
    assert panel._kilo_prefix_warm_pending is None
    assert calls
    assert calls[0][0][0] == "hello"
    assert calls[0][1].get("display_title") == "hello"
    panel.close()


def test_prefix_warm_worker_uses_a_disposable_session_and_closes_it(qapp) -> None:
    from aura.ui.widgets.chat_workers import _KiloPrefixWarmWorker

    calls: list[tuple] = []

    class _Client:
        initialized = True
        on_event = "panel-handler"
        on_permission = "panel-permission"

        def create_session(self, cwd):
            calls.append(("create", cwd))
            return {"sessionId": "warm-1"}

        def set_model(self, session_id, model):
            calls.append(("model", session_id, model))
            return {}

        def set_mode(self, session_id, mode):
            calls.append(("mode", session_id, mode))
            return {}

        def send_prompt(self, session_id, prompt, *, policy=None):
            calls.append(("prompt", session_id, prompt, self.on_event, self.on_permission))
            return object()

        def close_session(self, session_id):
            calls.append(("close", session_id))

        def resolve_permission(self, request_id, option_id):
            calls.append(("deny", request_id, option_id))

    client = _Client()
    worker = _KiloPrefixWarmWorker(
        client, "/tmp/workspace", "ollama/granite4.1:3b", mode="code"
    )

    worker.run()

    assert [call[0] for call in calls] == ["create", "model", "mode", "prompt", "close"]
    assert calls[3][1] == "warm-1"
    assert calls[3][3] is None
    handler = calls[3][4]
    assert callable(handler)
    assert client.on_event == "panel-handler"
    assert client.on_permission == "panel-permission"

    handler(SimpleNamespace(request_id=7))
    assert ("deny", 7, None) in calls


def test_prefix_warm_worker_swallows_failures(qapp) -> None:
    from aura.ui.widgets.chat_workers import _KiloPrefixWarmWorker

    class _Client:
        initialized = True
        on_event = None
        on_permission = None

        def create_session(self, cwd):
            raise RuntimeError("kilo unreachable")

    events: list[int] = []
    worker = _KiloPrefixWarmWorker(_Client(), "/tmp/workspace", "ollama/m")
    worker.finished.connect(lambda: events.append(1))
    worker.run()  # must not raise
    assert events == [1]


def test_prefix_warm_shows_and_clears_warming_status(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[_FakeWarm] = []

    class _Warm(_FakeWarm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(chat_panel_kilo_session, "_KiloPrefixWarmWorker", _Warm)
    panel = _ready_panel(qapp, app_state, monkeypatch)
    panel._set_status("Kilo ready")

    panel._maybe_start_kilo_prefix_warm()
    assert panel._status_text == "Warming local model..."
    assert len(created) == 1

    panel._on_kilo_prefix_warm_finished()
    assert panel._status_text == "Kilo ready"
    panel.close()


def test_warming_status_counts_elapsed_seconds(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    monkeypatch.setattr(chat_panel_kilo_session, "_KiloPrefixWarmWorker", _FakeWarm)
    panel = _ready_panel(qapp, app_state, monkeypatch)

    panel._maybe_start_kilo_prefix_warm()
    panel._kilo_prefix_warm_started_at = time.monotonic() - 65
    panel._update_kilo_warming_status()

    assert panel._status_text == "Warming local model... 65s"
    panel._on_kilo_prefix_warm_finished()
    panel.close()


def test_prefix_warm_rearms_when_mode_changed(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = _ready_panel(qapp, app_state, monkeypatch)
    panel._kilo_prefix_warm_model = "ollama/granite4.1:3b"
    panel._kilo_prefix_warm_mode = "code"
    panel._kilo_prefix_warm_cwd = str(app_state.workspace.root)
    monkeypatch.setattr(panel, "_kilo_mode_id", lambda: "plan")
    calls: list[int] = []
    monkeypatch.setattr(panel, "_maybe_start_kilo_prefix_warm", lambda: calls.append(1))

    panel._on_kilo_prefix_warm_finished()

    assert calls == [1]
    panel.close()


def test_idle_past_keep_alive_rearms_prefix_warm(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    from aura.ui.qt import Qt

    panel = _ready_panel(qapp, app_state, monkeypatch)
    calls: list[int] = []
    monkeypatch.setattr(panel, "_maybe_start_kilo_prefix_warm", lambda: calls.append(1))

    active = Qt.ApplicationState.ApplicationActive
    inactive = Qt.ApplicationState.ApplicationInactive
    panel._on_kilo_app_state_changed(inactive)
    panel._kilo_app_inactive_at = time.monotonic() - 7200
    panel._on_kilo_app_state_changed(active)

    assert calls == [1]
    panel.close()


def test_short_absence_does_not_rewarm_prefix(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    from aura.ui.qt import Qt

    panel = _ready_panel(qapp, app_state, monkeypatch)
    calls: list[int] = []
    monkeypatch.setattr(panel, "_maybe_start_kilo_prefix_warm", lambda: calls.append(1))

    active = Qt.ApplicationState.ApplicationActive
    inactive = Qt.ApplicationState.ApplicationInactive
    panel._on_kilo_app_state_changed(inactive)
    panel._kilo_app_inactive_at = time.monotonic() - 30
    panel._on_kilo_app_state_changed(active)

    assert calls == []
    panel.close()


def test_config_fingerprint_ignores_formatting_only_rewrite(
    qapp, app_state, tmp_path
) -> None:
    from aura.integrations.kilo_config import default_project_config_path

    panel = ChatPanel(app_state)
    path = default_project_config_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '{"model":"ollama/a","permission":{"edit":"ask"}}', encoding="utf-8"
    )
    first = panel._kilo_config_fingerprint(tmp_path)
    path.write_text(
        '{\n  "permission": {"edit": "ask"},\n  "model": "ollama/a"\n}\n',
        encoding="utf-8",
    )
    assert panel._kilo_config_fingerprint(tmp_path) == first
    path.write_text(
        '{"model":"ollama/b","permission":{"edit":"ask"}}', encoding="utf-8"
    )
    assert panel._kilo_config_fingerprint(tmp_path) != first
    panel.close()


def test_eviction_watch_rewarms_only_when_the_model_is_gone(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[_FakeWarm] = []

    class _Warm(_FakeWarm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(chat_panel_kilo_session, "_KiloPrefixWarmWorker", _Warm)
    panel = _ready_panel(qapp, app_state, monkeypatch)
    panel._maybe_start_kilo_prefix_warm()
    assert len(created) == 1
    assert panel._kilo_evict_watch_timer.interval() == 30_000
    assert panel._kilo_evict_watch_timer.isActive()

    panel._kilo_prefix_warm_worker = None
    panel._on_kilo_eviction_checked(True)
    assert len(created) == 1
    panel._on_kilo_eviction_checked(False)
    assert len(created) == 2
    panel.close()


def test_model_tooltip_shows_last_turn_summary(qapp, app_state, monkeypatch) -> None:
    panel = _ready_panel(qapp, app_state, monkeypatch)
    panel.state.model_manager = SimpleNamespace(
        config=SimpleNamespace(
            ai=SimpleNamespace(provider="ollama", model_name="qwen2.5-coder:3b", local_only=True)
        )
    )
    panel._kilo_last_turn_summary = "3.2k prompt · ttft 12.5s"

    assert "Last turn: 3.2k prompt" in panel._active_model_tooltip()
    panel.close()


def test_eviction_watch_skips_while_a_turn_is_running(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = _ready_panel(qapp, app_state, monkeypatch)
    monkeypatch.setattr(panel, "is_running", lambda: True)

    panel._check_kilo_model_eviction()

    assert getattr(panel, "_kilo_evict_check_thread", None) is None
    panel.close()


def test_send_probes_local_model_before_starting(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = _ready_panel(qapp, app_state, monkeypatch)
    panel._kilo_send_probe_force = True
    monkeypatch.setattr(panel, "_probe_kilo_model_eviction", lambda *a, **k: None)
    status = KiloStatus(available=True, path="kilo", version="test", acp_supported=True)

    panel._start_kilo_task("hello", status, display_title="hello")

    assert panel._kilo_send_probe_pending is not None
    started: list[tuple] = []
    monkeypatch.setattr(panel, "_start_kilo_task", lambda *a, **k: started.append((a, k)))
    assert started == []

    panel._on_kilo_eviction_checked(True)

    assert panel._kilo_send_probe_pending is None
    assert started and started[0][0][0] == "hello"
    panel.close()


def test_send_probe_warms_then_resumes_when_model_is_gone(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[_FakeWarm] = []

    class _Warm(_FakeWarm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(chat_panel_kilo_session, "_KiloPrefixWarmWorker", _Warm)
    panel = _ready_panel(qapp, app_state, monkeypatch)
    panel._kilo_send_probe_force = True
    monkeypatch.setattr(panel, "_probe_kilo_model_eviction", lambda *a, **k: None)
    status = KiloStatus(available=True, path="kilo", version="test", acp_supported=True)

    panel._start_kilo_task("hello", status, display_title="hello")
    panel._on_kilo_eviction_checked(False)

    assert len(created) == 1
    assert panel._kilo_send_probe_pending is None
    assert panel._kilo_prefix_warm_pending is not None
    panel.close()


def test_context_compaction_drop_rearms_the_warm_after_turn(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[_FakeWarm] = []

    class _Warm(_FakeWarm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(chat_panel_kilo_session, "_KiloPrefixWarmWorker", _Warm)
    panel = _ready_panel(qapp, app_state, monkeypatch)

    panel._note_kilo_context_usage(6000, 8192)
    panel._note_kilo_context_usage(2000, 8192)
    assert panel._kilo_rearm_warm_after_turn is True

    panel._cleanup_kilo_worker()

    assert len(created) == 1
    assert panel._kilo_rearm_warm_after_turn is False
    panel.close()


def test_small_context_usage_swing_does_not_rearm_the_warm(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = _ready_panel(qapp, app_state, monkeypatch)

    panel._note_kilo_context_usage(1000, 8192)
    panel._note_kilo_context_usage(400, 8192)

    assert not getattr(panel, "_kilo_rearm_warm_after_turn", False)
    panel.close()


def test_gateway_turn_telemetry_logs_and_summarizes(
    qapp, app_state, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import aura.core.config as config_module

    class _Gateway:
        def history(self):
            return [
                {
                    "started_at": 100.0,
                    "prompt_tokens": 3200,
                    "cached_tokens": 1400,
                    "completion_tokens": 42,
                    "decode_tokens_per_s": 18.2,
                    "ttft_s": 12.5,
                    "round": 2,
                    "tool_result_tokens_est": 800,
                }
            ]

    panel = _ready_panel(qapp, app_state, monkeypatch)
    panel._kilo_ollama_gateway = _Gateway()
    monkeypatch.setattr(config_module, "data_dir", lambda: tmp_path)

    panel._record_kilo_gateway_telemetry()

    rows = (tmp_path / "agent-turns.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 1
    assert "2 rounds" in panel._kilo_last_turn_summary
    assert "0.8k tool" in panel._kilo_last_turn_summary
    assert "3.2k prompt" in panel._kilo_last_turn_summary
    panel.close()
