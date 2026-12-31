"""Workspace lifecycle: roots, file watching, LSP supervision, repo rules."""
from __future__ import annotations

import threading
from collections import deque
from pathlib import Path

from aura.core.state import AppState
from aura.core.task_manager import TaskManager
from aura.ui.qt import QFileSystemWatcher, QObject, QTimer, Signal

_WATCH_MAX_DIRS = 800
_WATCH_MAX_FILES = 2500
_WATCH_ADD_BATCH = 120


class _WorkspaceWatcher(QObject):
    """QFileSystemWatcher wrapper that reports debounced workspace changes.

    Kept importable as ``aura.ui.main_window._WorkspaceWatcher`` for backward
    compatibility with existing tests and extensions.
    """

    files_changed = Signal(list)
    _tree_scanned = Signal(int, object)

    def __init__(self, parent: QObject | None = None, *, debounce_ms: int = 400) -> None:
        super().__init__(parent)
        self._fs = QFileSystemWatcher(self)
        self._fs.directoryChanged.connect(self._on_directory_changed)
        self._fs.fileChanged.connect(self._on_file_changed)
        self._root: Path | None = None
        self._pending: set[str] = set()
        self._pending_rescan = False
        self._pending_paths: deque[str] = deque()
        self._scan_generation = 0
        self._tree_scanned.connect(self._on_tree_scanned)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(debounce_ms)
        self._timer.timeout.connect(self._flush)

    def watch(self, root) -> None:
        self.stop()
        base = Path(root).resolve()
        if not base.is_dir():
            return
        self._root = base
        self._prime_root(base)
        self._scan_generation += 1
        generation = self._scan_generation
        threading.Thread(
            target=self._scan_tree,
            args=(base, generation),
            name="kali-watcher-scan",
            daemon=True,
        ).start()

    def stop(self) -> None:
        self._timer.stop()
        self._pending.clear()
        self._pending_paths.clear()
        self._pending_rescan = False
        self._scan_generation += 1
        watched = self._fs.files() + self._fs.directories()
        if watched:
            self._fs.removePaths(watched)
        self._root = None

    def _indexable(self, path: Path) -> bool:
        from aura.core.symbol_index import _LANG_BY_SUFFIX, _is_secret

        return (
            path.is_file()
            and path.suffix.lower() in _LANG_BY_SUFFIX
            and not _is_secret(path.name)
        )

    def _prime_root(self, base: Path) -> None:
        from aura.core.project_index import IGNORE_DIRS

        paths = [str(base)]
        try:
            for entry in base.iterdir():
                try:
                    if entry.is_dir():
                        if entry.name not in IGNORE_DIRS:
                            paths.append(str(entry))
                    elif self._indexable(entry):
                        paths.append(str(entry))
                except OSError:
                    continue
        except OSError:
            pass
        self._fs.addPaths(paths)

    def _collect_tree(self, base: Path) -> list[str]:
        from aura.core.project_index import IGNORE_DIRS

        dirs: list[Path] = []
        files: list[Path] = []
        stack = [base]
        while stack and len(dirs) < _WATCH_MAX_DIRS and len(files) < _WATCH_MAX_FILES:
            current = stack.pop()
            try:
                entries = sorted(current.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            dirs.append(current)
            for entry in entries:
                if entry.is_dir():
                    if entry.name not in IGNORE_DIRS and len(dirs) < _WATCH_MAX_DIRS:
                        stack.append(entry)
                elif len(files) < _WATCH_MAX_FILES and self._indexable(entry):
                    files.append(entry)
        return [str(p) for p in dirs] + [str(p) for p in files]

    def _scan_tree(self, base: Path, generation: int) -> None:
        paths = self._collect_tree(base)
        try:
            self._tree_scanned.emit(generation, paths)
        except RuntimeError:
            return

    def _on_tree_scanned(self, generation: int, paths) -> None:
        if generation != self._scan_generation or self._root is None:
            return
        self._pending_paths.extend(paths or [])
        self._drain_watch_paths()

    def _drain_watch_paths(self) -> None:
        batch: list[str] = []
        while self._pending_paths and len(batch) < _WATCH_ADD_BATCH:
            batch.append(self._pending_paths.popleft())
        if batch:
            watched = set(self._fs.directories()) | set(self._fs.files())
            fresh = [p for p in batch if p not in watched]
            if fresh:
                self._fs.addPaths(fresh)
        if self._pending_paths:
            QTimer.singleShot(0, self._drain_watch_paths)

    def _on_directory_changed(self, path: str) -> None:
        self._pending_rescan = True
        self._arm_timer()
        changed = Path(path)
        if self._root is not None and changed.is_dir():
            try:
                watched = set(self._fs.directories()) | set(self._fs.files())
                for child in changed.iterdir():
                    if child.is_dir() and str(child) not in watched:
                        fresh = [p for p in self._collect_tree(child) if p not in watched]
                        if fresh:
                            self._fs.addPaths(fresh)
                        break
            except OSError:
                pass

    def _on_file_changed(self, path: str) -> None:
        target = Path(path)
        if not target.exists():
            self._pending.add(path)
        elif self._root is not None and self._indexable(target):
            self._pending.add(path)
            if path not in self._fs.files():
                self._fs.addPath(path)
        self._arm_timer()

    def _arm_timer(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def _flush(self) -> None:
        if self._pending_rescan:
            self._pending_rescan = False
            self._pending.clear()
            self.files_changed.emit([])
            return
        if self._pending:
            paths = sorted(self._pending)
            self._pending.clear()
            self.files_changed.emit(paths)


class WorkspaceService(QObject):
    """Business operations for opening roots and keeping indexes in sync."""

    workspace_opened = Signal(str)
    files_changed = Signal(list)

    def __init__(
        self,
        state: AppState,
        task_manager: TaskManager | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self.tasks = task_manager or TaskManager()
        self._watcher: _WorkspaceWatcher | None = None
        self._lsp_supervisor = None

    @property
    def watcher(self) -> _WorkspaceWatcher | None:
        return self._watcher

    @property
    def lsp_supervisor(self):
        return self._lsp_supervisor

    @property
    def root(self) -> Path | None:
        return self.state.workspace.root

    @property
    def roots(self) -> list[Path]:
        return list(self.state.workspace.roots)

    def open(self, path: str) -> Path:
        target = Path(path).expanduser().resolve()
        existing = {root.resolve() for root in self.state.workspace.roots}
        if existing and existing != {target}:
            self.state.workspace.close_all()
        root = self.state.workspace.open(path)
        self.state.config_service.add_recent_workspace(str(root))
        self.state.events.workspace_opened.emit(str(root))
        self.workspace_opened.emit(str(root))
        return root

    def open_additional(self, path: str) -> Path:
        root = self.state.workspace.open(path, primary=False)
        self.state.config_service.add_recent_workspace(str(root))
        self.workspace_opened.emit(str(root))
        return root

    def start_watching(self, root) -> None:
        if self._watcher is None:
            self._watcher = _WorkspaceWatcher(self)
            self._watcher.files_changed.connect(self._on_files_changed)
        self._watcher.watch(root)

    def stop_watching(self) -> None:
        if self._watcher is not None:
            self._watcher.stop()

    def _on_files_changed(self, paths: list) -> None:
        self.files_changed.emit(list(paths or []))

    def sync_lsp_files(self, paths: list) -> None:
        supervisor = self._lsp_supervisor
        if supervisor is None or not paths:
            return
        try:
            from aura.core.lsp_supervisor import MAX_SYNC_FILES

            for raw in list(paths)[:MAX_SYNC_FILES]:
                try:
                    supervisor.sync_file(raw)
                except Exception:
                    pass
        except Exception:
            pass

    def restart_lsp(self, root) -> None:
        old = self._lsp_supervisor
        if old is not None:
            try:
                old.shutdown()
            except Exception:
                pass
        try:
            from aura.core.lsp_supervisor import WorkspaceLSP

            supervisor = WorkspaceLSP(root)
            supervisor.start()
            self._lsp_supervisor = supervisor
        except Exception:
            self._lsp_supervisor = None

    def diagnostics(self, *, limit: int = 40) -> list[dict]:
        supervisor = self._lsp_supervisor
        if supervisor is None:
            return []
        try:
            return list(supervisor.diagnostics(limit=limit))
        except Exception:
            return []

    def shutdown(self) -> None:
        self.stop_watching()
        if self._lsp_supervisor is not None:
            try:
                self._lsp_supervisor.shutdown()
            except Exception:
                pass
            self._lsp_supervisor = None
