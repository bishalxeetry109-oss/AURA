"""Stage 06.4.5 deterministic Qt lifecycle and cleanup guards."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

try:
    from shiboken6 import isValid
except ImportError:  # pragma: no cover - compatibility with alternate Qt builds
    from PySide6.shiboken import isValid  # type: ignore[no-redef]

from PySide6.QtCore import QCoreApplication, QEvent, QTimer
from PySide6.QtWidgets import QWidget

from aura.ui.main_window import MainWindow


def _flush_deferred_deletes(qapp) -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


def test_deferred_delete_invalidates_widget_before_next_test(qapp) -> None:
    widget = QWidget()
    widget.show()
    qapp.processEvents()
    assert isValid(widget)
    widget.close()
    widget.deleteLater()
    assert isValid(widget)
    _flush_deferred_deletes(qapp)
    assert not isValid(widget)


def test_main_window_construction_destruction_and_repeated_creation(
    qapp, app_state
) -> None:
    counts: list[int] = []
    for _ in range(2):
        window = MainWindow(app_state)
        window.show()
        qapp.processEvents()
        assert window.isVisible()
        window.close()
        for widget in list(qapp.topLevelWidgets()):
            widget.close()
            widget.deleteLater()
        _flush_deferred_deletes(qapp)
        assert not any(isinstance(w, MainWindow) for w in qapp.topLevelWidgets())
        counts.append(len(qapp.topLevelWidgets()))
    assert counts == [0, 0]


def test_timer_callback_is_cancelled_when_receiver_is_deleted(qapp) -> None:
    widget = QWidget()
    fired: list[int] = []
    QTimer.singleShot(0, widget, lambda: fired.append(1))
    widget.close()
    widget.deleteLater()
    _flush_deferred_deletes(qapp)
    qapp.processEvents()
    assert not isValid(widget)
    assert fired == []


def test_child_widget_deletion_does_not_leave_top_level_widgets(qapp) -> None:
    host = QWidget()
    host.setObjectName("stage0645-host")
    child = QWidget(host)
    host.show()
    qapp.processEvents()
    assert child.isVisible()
    host.close()
    host.deleteLater()
    _flush_deferred_deletes(qapp)
    assert all(w.objectName() != "stage0645-host" for w in qapp.topLevelWidgets())


def test_shared_global_thread_pool_remains_usable(qapp) -> None:
    import threading

    from PySide6.QtCore import QRunnable, QThreadPool

    done = threading.Event()

    class _Probe(QRunnable):
        def run(self) -> None:
            done.set()

    pool = QThreadPool.globalInstance()
    assert pool is QThreadPool.globalInstance()
    pool.start(_Probe())
    assert done.wait(2.0)
    assert pool.waitForDone(2000)
