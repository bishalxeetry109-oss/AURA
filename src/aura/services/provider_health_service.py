"""Background provider health checks (off the Qt GUI thread)."""
from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from typing import Any

from aura.ui.qt import QObject, QRunnable, QThreadPool, Signal

PROVIDER_HEALTH_TIMEOUT_SECONDS = 8.0

_ACTIVE_PROVIDER_HEALTH_SIGNALS: set[_ProviderHealthSignals] = set()
_PROVIDER_HEALTH_SIGNALS_LOCK = threading.Lock()


class _ProviderHealthSignals(QObject):
    completed = Signal(bool, str)


class _ProviderHealthWorker(QRunnable):
    def __init__(self, list_models: Callable[[], Awaitable[list[Any]]]) -> None:
        super().__init__()
        self._list_models = list_models
        self.signals = _ProviderHealthSignals()
        self._cancelled = False
        self._signal_lock = threading.Lock()
        with _PROVIDER_HEALTH_SIGNALS_LOCK:
            _ACTIVE_PROVIDER_HEALTH_SIGNALS.add(self.signals)

    def cancel(self) -> None:
        with self._signal_lock:
            self._cancelled = True

    def run(self) -> None:
        from aura.ai.http_pool import run_async
        from aura.ai.model_manager import ModelConnectionError

        try:
            models = run_async(
                asyncio.wait_for(
                    self._list_models(),
                    timeout=PROVIDER_HEALTH_TIMEOUT_SECONDS,
                )
            )
            result = (True, f"{len(models)} models available")
        except ModelConnectionError as exc:
            result = (False, str(exc))
        except TimeoutError:
            result = (
                False,
                f"Provider health check timed out after {PROVIDER_HEALTH_TIMEOUT_SECONDS:g} seconds",
            )
        except Exception as exc:
            result = (False, f"{type(exc).__name__}: {exc}")
        try:
            with self._signal_lock:
                if not self._cancelled:
                    try:
                        self.signals.completed.emit(*result)
                    except RuntimeError:
                        pass  # window (signal source) was deleted mid-check
        finally:
            with _PROVIDER_HEALTH_SIGNALS_LOCK:
                _ACTIVE_PROVIDER_HEALTH_SIGNALS.discard(self.signals)


class ProviderHealthService(QObject):
    """Owns at most one in-flight provider health probe."""

    completed = Signal(bool, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._worker: _ProviderHealthWorker | None = None

    @property
    def worker(self) -> _ProviderHealthWorker | None:
        return self._worker

    @property
    def is_running(self) -> bool:
        return self._worker is not None

    def check(self, list_models: Callable[[], Awaitable[list[Any]]]) -> bool:
        if self._worker is not None:
            return False
        worker = _ProviderHealthWorker(list_models)
        self._worker = worker
        worker.signals.completed.connect(self._on_completed)
        QThreadPool.globalInstance().start(worker)
        return True

    def _on_completed(self, healthy: bool, detail: str) -> None:
        self._worker = None
        self.completed.emit(healthy, detail)

    def cancel(self) -> None:
        worker = self._worker
        if worker is not None:
            worker.cancel()
            self._worker = None

    def shutdown(self) -> None:
        self.cancel()
