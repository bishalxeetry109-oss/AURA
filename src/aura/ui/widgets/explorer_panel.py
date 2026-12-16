"""Unified Explorer panel: Files / Search / Git segmented tabs.

Kilo-style single right panel that hosts the existing ProjectExplorer,
SearchPanel and GitPanel instances behind a segmented tab strip, with a
live git change count on the Git tab and an async git-status provider
shared with the file tree for status decorations.
"""
from __future__ import annotations

import time

from aura.ui.qt import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QObject,
    QRunnable,
    QStackedWidget,
    Qt,
    QThreadPool,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)

TAB_FILES = "files"
TAB_SEARCH = "search"
TAB_GIT = "git"


class _GitStatusWorkerSignals(QObject):
    done = Signal(dict)
    failed = Signal(str)


class _GitStatusWorker(QRunnable):
    """Runs ``git status --porcelain`` off the GUI thread."""

    def __init__(self, root: str) -> None:
        super().__init__()
        self._root = root
        self.signals = _GitStatusWorkerSignals()

    def run(self) -> None:  # noqa: N802 (Qt API)
        try:
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(self._root)
            if not adapter.is_repo():
                self.signals.done.emit({})
                return
            status = adapter.status()
            entries: dict[str, tuple[str, str]] = {}
            for e in status.entries:
                entries[e.path.replace("\\", "/")] = (e.index_status, e.worktree_status)
            self.signals.done.emit(entries)
        except Exception as exc:
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")


class GitStatusProvider(QObject):
    """Cached, async git status for the workspace root.

    ``updated`` emits a ``{repo_rel_path: (index_status, worktree_status)}``
    dict. Fetches are debounced with a TTL so multiple refresh requests in
    quick succession (workspace open, run finished, panel shown) trigger at
    most one git process per TTL window.
    """

    updated = Signal(dict)

    def __init__(self, ttl_seconds: float = 5.0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root = ""
        self._ttl = ttl_seconds
        self._last_fetch = 0.0
        self._status: dict[str, tuple[str, str]] = {}
        self._busy = False
        self._pending = False

    def root(self) -> str:
        return self._root

    def status(self) -> dict[str, tuple[str, str]]:
        return self._status

    def entry_count(self) -> int:
        return len(self._status)

    def set_root(self, root: str, force: bool = False) -> None:
        self._root = root or ""
        self.refresh(force=True) if force else self.refresh()

    def refresh(self, force: bool = False) -> None:
        if not self._root:
            if self._status:
                self._status = {}
                self.updated.emit(self._status)
            return
        now = time.monotonic()
        if self._busy:
            self._pending = True
            return
        if not force and (now - self._last_fetch) < self._ttl:
            return
        self._busy = True
        self._last_fetch = now
        worker = _GitStatusWorker(self._root)
        worker.signals.done.connect(self._on_done)
        worker.signals.failed.connect(self._on_failed)
        QThreadPool.globalInstance().start(worker)

    @Slot(dict)
    def _on_done(self, entries: dict) -> None:
        self._busy = False
        self._status = entries
        self.updated.emit(entries)
        if self._pending:
            self._pending = False
            self.refresh(force=True)

    @Slot(str)
    def _on_failed(self, _message: str) -> None:
        # A failed git call (not a repo, git missing) means "no status".
        self._busy = False
        self._status = {}
        self.updated.emit(self._status)
        if self._pending:
            self._pending = False


class ExplorerPanel(QWidget):
    """Files / Search / Git panel with a segmented tab strip."""

    tab_changed = Signal(str)
    collapse_requested = Signal()

    _TABS = ((TAB_FILES, "Files"), (TAB_SEARCH, "Search"), (TAB_GIT, "Git"))

    def __init__(
        self,
        files: QWidget,
        search: QWidget,
        git: QWidget,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("explorerPanel")
        self._files = files
        self._search = search
        self._git = git
        self.git_provider = GitStatusProvider(self)
        self._build_ui()
        self.git_provider.updated.connect(self._on_git_status)
        if hasattr(files, "set_git_provider"):
            files.set_git_provider(self.git_provider)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("explorerPanelHeader")
        h = QHBoxLayout(header)
        h.setContentsMargins(12, 8, 8, 8)
        title = QLabel("Explorer")
        title.setObjectName("panelTitle")
        h.addWidget(title)
        h.addStretch(1)
        collapse_btn = QToolButton()
        collapse_btn.setObjectName("explorerActionButton")
        collapse_btn.setText("⏵")
        collapse_btn.setAutoRaise(True)
        collapse_btn.setToolTip("Hide the Explorer panel")
        collapse_btn.clicked.connect(self.collapse_requested.emit)
        h.addWidget(collapse_btn)
        layout.addWidget(header)

        self._tab_buttons: dict[str, QToolButton] = {}
        tab_row = QFrame()
        tab_row.setObjectName("explorerTabRow")
        t = QHBoxLayout(tab_row)
        t.setContentsMargins(8, 0, 8, 0)
        t.setSpacing(4)
        for key, label in self._TABS:
            btn = QToolButton()
            btn.setObjectName("explorerTabButton")
            btn.setText(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self.switch_tab(k))
            t.addWidget(btn)
            self._tab_buttons[key] = btn
        t.addStretch(1)
        layout.addWidget(tab_row)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._files)
        self.stack.addWidget(self._search)
        self.stack.addWidget(self._git)
        layout.addWidget(self.stack, 1)

    # ------------------------------------------------------------- public
    def switch_tab(self, key: str) -> None:
        index = {TAB_FILES: 0, TAB_SEARCH: 1, TAB_GIT: 2}.get(key, 0)
        self.stack.setCurrentIndex(index)
        for k, btn in self._tab_buttons.items():
            btn.setChecked(k == key)
        if key == TAB_GIT:
            self.git_provider.refresh(force=True)
        self.tab_changed.emit(key)

    def current_tab(self) -> str:
        return {0: TAB_FILES, 1: TAB_SEARCH, 2: TAB_GIT}.get(self.stack.currentIndex(), TAB_FILES)

    def set_root(self, root: str) -> None:
        if hasattr(self._search, "set_root"):
            self._search.set_root(root)
        self.git_provider.set_root(root, force=True)

    def refresh_git(self) -> None:
        self.git_provider.refresh(force=True)

    # ------------------------------------------------------------ internal
    @Slot(dict)
    def _on_git_status(self, entries: dict) -> None:
        count = len(entries)
        btn = self._tab_buttons[TAB_GIT]
        btn.setText(f"Git ({count})" if count else "Git")
