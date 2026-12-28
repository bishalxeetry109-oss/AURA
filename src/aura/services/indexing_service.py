"""Workspace indexing: symbol store updates, project memory and index stats."""
from __future__ import annotations

from pathlib import Path

from aura.core.context_budget import WorkspaceIndex, workspace_index_stats
from aura.core.state import AppState
from aura.core.task_manager import TaskManager
from aura.ui.qt import QObject, QRunnable, QThreadPool, Signal


class _IndexFileWorker(QRunnable):
    """Incrementally re-indexes one saved file in the symbol store."""

    def __init__(self, root: str, path: str) -> None:
        super().__init__()
        self._root = root
        self._path = path

    def run(self) -> None:
        try:
            from aura.core.config import data_dir
            from aura.core.symbol_index import SymbolIndex

            SymbolIndex(data_dir() / "symbols.db").index_file(self._root, self._path)
        except Exception:
            pass


class _WatchIndexSignals(QObject):
    done = Signal()


class _WatchIndexWorker(QRunnable):
    """Re-index symbols after external workspace changes."""

    def __init__(self, root: str, paths: list[str]) -> None:
        super().__init__()
        self._root = root
        self._paths = paths
        self.signals = _WatchIndexSignals()

    def run(self) -> None:
        try:
            from aura.core.config import data_dir
            from aura.core.symbol_index import _LANG_BY_SUFFIX, SymbolIndex, _is_secret

            index = SymbolIndex(data_dir() / "symbols.db")
            base = Path(self._root).resolve()
            if not self._paths:
                index.index_merkle(base)
            else:
                touched = False
                for raw in self._paths:
                    path = Path(raw)
                    if not path.is_absolute():
                        path = base / raw
                    if not path.exists():
                        if index.remove_file(base, path):
                            touched = True
                        continue
                    if path.suffix.lower() not in _LANG_BY_SUFFIX or _is_secret(path.name):
                        continue
                    if index.index_file(base, path, rebuild_fts=False):
                        touched = True
                if touched:
                    index.rebuild_fts()
        except Exception:
            pass
        finally:
            try:
                self.signals.done.emit()
            except RuntimeError:
                pass


class IndexingService(QObject):
    """Runs all index maintenance off the GUI thread and reports via signals."""

    index_ready = Signal()
    reindex_finished = Signal(int)
    watch_index_done = Signal()

    def __init__(
        self,
        state: AppState,
        task_manager: TaskManager | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self.tasks = task_manager or TaskManager()
        self._cache: dict[str, WorkspaceIndex] = {}
        self._pending: set[str] = set()
        self._reindex_quiet = False
        self._reindex_error = ""
        self._watch_worker: _WatchIndexWorker | None = None

    @property
    def watch_worker(self) -> _WatchIndexWorker | None:
        return self._watch_worker

    def workspace_index(self, root) -> WorkspaceIndex:
        key = str(root)
        cached = self._cache.get(key)
        if cached is None:
            cached = WorkspaceIndex()
            self._cache[key] = cached
            if key not in self._pending:
                self._pending.add(key)
                self.tasks.submit(
                    "workspace-index",
                    self._compute_index,
                    kind="workspace-index",
                    args=(key, root),
                )
        return cached

    def invalidate(self) -> None:
        self._cache.clear()

    def _compute_index(self, key: str, root) -> None:
        try:
            stats = workspace_index_stats(root)
        except Exception:
            stats = WorkspaceIndex()
        self._cache[key] = stats
        self._pending.discard(key)
        self.index_ready.emit()

    def reindex_file(self, path: str) -> bool:
        root = str(self.state.workspace.root or "")
        if not root or not path:
            return False
        try:
            QThreadPool.globalInstance().start(_IndexFileWorker(root, path))
            return True
        except Exception:
            return False

    def on_files_changed(self, paths: list) -> bool:
        root = str(self.state.workspace.root or "")
        if not root or self._watch_worker is not None:
            return False
        worker = _WatchIndexWorker(root, list(paths or []))
        worker.signals.done.connect(self._on_watch_done)
        self._watch_worker = worker
        QThreadPool.globalInstance().start(worker)
        return True

    def _on_watch_done(self) -> None:
        self._watch_worker = None
        self.watch_index_done.emit()

    def reindex_project(self, quiet: bool = False) -> bool:
        self._cache.clear()
        self._reindex_quiet = quiet
        try:
            root = self.state.workspace.root
        except Exception:
            root = None
        if root is None or self.state.project_memory is None:
            return False

        def _work(_task=None) -> None:
            try:
                count = self.state.refresh_project_memory()
            except Exception as exc:
                self._reindex_error = f"{type(exc).__name__}: {exc}"
                self.reindex_finished.emit(-1)
                return
            self._reindex_error = ""
            self.reindex_finished.emit(count)

        self.tasks.submit("project-memory-scan", _work, kind="project-memory")
        return True

    def cancel(self) -> None:
        self.tasks.cancel_kind("project-memory")
        self.tasks.cancel_kind("workspace-index")

    def shutdown(self) -> None:
        self.cancel()
