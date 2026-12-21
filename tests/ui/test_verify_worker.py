"""Auto-verify worker uses the warm daemon and falls back to a cold run."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    try:
        import PyQt6  # noqa: F401
    except Exception:
        pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


class _StubDaemon:
    def __init__(self, result):
        self._result = result
        self.calls = []

    def run(self, targets, cwd):
        self.calls.append((list(targets), cwd))
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def _run_worker(worker):
    results = []
    worker.finished_with_result.connect(lambda code, cmd, out: results.append((code, out)))
    worker.run()
    assert len(results) == 1
    return results[0]


def test_verify_worker_prefers_warm_daemon(qapp, tmp_path, monkeypatch):
    from aura.core import test_daemon
    from aura.ui.widgets.chat_panel import _VerifyWorker

    stub = _StubDaemon((3, "daemon-ran"))
    monkeypatch.setattr(test_daemon, "get_daemon", lambda: stub)

    worker = _VerifyWorker("python -m pytest -q", str(tmp_path), targets=["test_a.py"])
    code, out = _run_worker(worker)
    assert code == 3
    assert "daemon-ran" in out
    assert stub.calls == [(["test_a.py"], str(tmp_path))]


def test_verify_worker_cold_falls_back_when_daemon_raises(qapp, tmp_path, monkeypatch):
    from aura.core import test_daemon
    from aura.ui.widgets.chat_panel import _VerifyWorker

    (tmp_path / "test_fail.py").write_text("def test_fail():\n    assert 1 == 2\n", encoding="utf-8")
    monkeypatch.setattr(test_daemon, "get_daemon", lambda: (_ for _ in ()).throw(RuntimeError("no daemon")))

    worker = _VerifyWorker(
        f'{__import__("sys").executable} -m pytest -q test_fail.py',
        str(tmp_path),
        targets=["test_fail.py"],
    )
    code, out = _run_worker(worker)
    assert code != 0
    assert "failed" in out.lower()


def test_verify_worker_cold_when_no_targets(qapp, tmp_path, monkeypatch):
    from aura.core import test_daemon
    from aura.ui.widgets.chat_panel import _VerifyWorker

    stub = _StubDaemon((0, "should-not-run"))
    monkeypatch.setattr(test_daemon, "get_daemon", lambda: stub)

    (tmp_path / "cold.py").write_text("print('cold-ok')\n", encoding="utf-8")
    worker = _VerifyWorker(
        f'{__import__("sys").executable} cold.py',
        str(tmp_path),
        targets=[],
    )
    code, out = _run_worker(worker)
    assert code == 0
    assert "cold-ok" in out
    assert stub.calls == []

def test_verify_worker_cancel_kills_cold_run(qapp, tmp_path, monkeypatch):
    """Cancelling a cold (non-daemon) verify run emits the -999 sentinel."""
    from aura.core import test_daemon
    from aura.ui.widgets.chat_panel import _VerifyWorker

    monkeypatch.setattr(test_daemon, "get_daemon", lambda: (_ for _ in ()).throw(RuntimeError("no daemon")))
    (tmp_path / "slow.py").write_text("import time; time.sleep(30)\n", encoding="utf-8")
    worker = _VerifyWorker(
        f'{__import__("sys").executable} slow.py',
        str(tmp_path),
        targets=[],
    )
    results = []
    worker.finished_with_result.connect(lambda code, cmd, out: results.append((code, out)))

    import threading

    threading.Timer(0.3, worker.cancel).start()
    worker.run()
    assert results and results[0][0] == -999
