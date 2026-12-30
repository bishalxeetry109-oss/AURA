"""Baseline preparation overlaps ACP setup but finishes before any prompt."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets import chat_workers
from aura.ui.widgets.chat_workers import KiloWorker


class _Client:
    connected = True
    initialized = True
    on_event = None
    on_permission = None
    auth_status = "unknown"

    def __init__(self, order: list[str]) -> None:
        self.order = order

    def get_capabilities(self):
        self.order.append("caps")
        return SimpleNamespace(
            auth_status=None, runtime_version="t", protocol_version=1, auth_methods=()
        )

    def create_session(self, cwd):
        self.order.append("session")
        return {"sessionId": "s1", "configOptions": []}

    def set_model(self, session_id, model):
        return {"sessionId": "s1", "configOptions": []}

    def selected_model(self, session_id):
        return ""


def _fake_prompt(order: list[str]):
    def prompt(client, session_id, text, *, policy=None, timeout=None):
        order.append("prompt")
        return SimpleNamespace(stop_reason="end_turn", exit_code=0, session_id=session_id)

    return prompt


def test_worker_overlaps_baseline_with_acp_setup(qapp, monkeypatch) -> None:
    order: list[str] = []
    client = _Client(order)
    monkeypatch.setattr(chat_workers, "send_prompt_with_policy", _fake_prompt(order))

    def baseline() -> None:
        order.append("baseline-start")
        time.sleep(0.05)
        order.append("baseline-end")

    worker = KiloWorker(
        None,  # type: ignore[arg-type] - CLI unused on the ACP path
        client,  # type: ignore[arg-type]
        "hi",
        "kilo/test-model",
        "C:/tmp/workspace",
        prepare_baseline=baseline,
    )
    worker.run()

    assert order.index("baseline-start") < order.index("caps")
    assert order.index("baseline-end") < order.index("prompt")


def test_worker_fails_when_baseline_preparation_raises(qapp, monkeypatch) -> None:
    order: list[str] = []
    client = _Client(order)
    monkeypatch.setattr(chat_workers, "send_prompt_with_policy", _fake_prompt(order))
    errors: list[str] = []

    def baseline() -> None:
        raise RuntimeError("checkpoint failed")

    worker = KiloWorker(
        None,  # type: ignore[arg-type]
        client,  # type: ignore[arg-type]
        "hi",
        "kilo/test-model",
        "C:/tmp/workspace",
        prepare_baseline=baseline,
    )
    worker.failed.connect(errors.append)
    worker.run()

    assert any("checkpoint failed" in err for err in errors)
    assert "prompt" not in order


def test_worker_skips_baseline_when_cancelled_before_run(qapp, monkeypatch) -> None:
    order: list[str] = []
    client = _Client(order)
    monkeypatch.setattr(chat_workers, "send_prompt_with_policy", _fake_prompt(order))
    called = threading.Event()

    def baseline() -> None:
        called.set()

    worker = KiloWorker(
        None,  # type: ignore[arg-type]
        client,  # type: ignore[arg-type]
        "hi",
        "kilo/test-model",
        "C:/tmp/workspace",
        prepare_baseline=baseline,
    )
    worker._cancelled = True
    worker.run()

    assert not called.is_set()
