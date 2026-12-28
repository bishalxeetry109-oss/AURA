"""Automation scheduling and workflow execution off the GUI thread."""
from __future__ import annotations

from collections.abc import Callable

from aura.core.state import AppState
from aura.ui.qt import QObject, QThread, QTimer, Signal


class _AutomationWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, engine, workflow, trigger_type=None):
        super().__init__()
        self.engine = engine
        self.workflow = workflow
        self.trigger_type = trigger_type

    def run(self):
        try:
            run = self.engine.run_workflow(self.workflow, trigger_type=self.trigger_type)
            self.finished.emit(run)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class AutomationService(QObject):
    """Owns the schedule timer and the single running workflow thread."""

    started = Signal(str)
    finished = Signal(object)
    failed = Signal(str)
    busy = Signal()

    def __init__(self, state: AppState, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._thread: QThread | None = None
        self._worker: _AutomationWorker | None = None
        self._timer: QTimer | None = None
        self._check_due: Callable[[], None] | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    @property
    def timer(self) -> QTimer | None:
        return self._timer

    def start(self) -> None:
        if self._timer is None:
            self._timer = QTimer(self)
            self._timer.setInterval(30000)
            self._timer.timeout.connect(self._poll)
        self._timer.start()

    def start_scheduler(self, check_due: Callable[[], None], *, interval_ms: int = 30000) -> None:
        self._check_due = check_due
        if self._timer is None:
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._poll)
        self._timer.setInterval(interval_ms)
        self._timer.start()

    def _poll(self) -> None:
        if self.is_running or self._check_due is None:
            return
        self._check_due()

    def run_workflow(self, engine, workflow, trigger_type=None) -> bool:
        if self.is_running:
            self.busy.emit()
            return False
        thread = QThread(self)
        worker = _AutomationWorker(engine, workflow, trigger_type)
        self._thread = thread
        self._worker = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(self._cleanup)
        thread.start()
        name = getattr(workflow, "name", "workflow")
        self.started.emit(str(name))
        return True

    def _on_finished(self, run) -> None:
        self.finished.emit(run)

    def _on_failed(self, message: str) -> None:
        self.failed.emit(message)

    def _cleanup(self) -> None:
        worker = self._worker
        thread = self._thread
        self._worker = None
        self._thread = None
        if worker is not None:
            worker.deleteLater()
        if thread is not None:
            thread.deleteLater()

    def shutdown(self) -> None:
        if self._timer is not None:
            self._timer.stop()
        if self.is_running and self._thread is not None:
            self._thread.quit()
            self._thread.wait(2000)
        self._cleanup()
