"""Unified Explorer panel: Kilo-style project sidebar stack.

Kilo layout (top to bottom): a project selector card (folder tile,
workspace name, parent path, change-project chevron), then collapsible
sections — Explorer (file tree), Source Control (git, with a live
change-count badge) and Search. The sections stack instead of hiding
behind tabs, so the git changes sit directly below the file tree, and an
async git-status provider is shared with the file tree for decorations.
"""
from __future__ import annotations

import time
from pathlib import Path

from aura.ui.qt import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QObject,
    QRunnable,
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
        self._roots: list[str] = []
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

    def set_root(self, root: str | list[str], force: bool = False) -> None:
        if isinstance(root, list):
            self._roots = [r or "" for r in root if r]
            self._root = self._roots[0] if self._roots else ""
        else:
            self._root = root or ""
            self._roots = [self._root] if self._root else []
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
    """Project selector + Explorer / Source Control / Search sections."""

    tab_changed = Signal(str)
    collapse_requested = Signal()
    project_open_requested = Signal()

    _TABS = ((TAB_FILES, "EXPLORER"), (TAB_SEARCH, "SEARCH"), (TAB_GIT, "SOURCE CONTROL"))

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
        self._current_tab = TAB_FILES
        self._sections: dict[str, tuple[QToolButton, QWidget, QLabel | None, str]] = {}
        self._build_ui()
        self.git_provider.updated.connect(self._on_git_status)
        if hasattr(files, "set_git_provider"):
            files.set_git_provider(self.git_provider)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_project_selector())

        self._files.setMinimumHeight(150)
        self._git.setMinimumHeight(180)
        self._search.setMinimumHeight(130)
        layout.addWidget(self._section(TAB_FILES, "EXPLORER", self._files), 3)
        layout.addWidget(self._section(TAB_GIT, "SOURCE CONTROL", self._git, badge=True), 2)
        layout.addWidget(
            self._section(TAB_SEARCH, "SEARCH", self._search, expanded=False), 1
        )

        # Legacy handle: callers/tests that reached for the old tab strip
        # buttons now find the section headers keyed by tab.
        self._tab_buttons = {k: v[0] for k, v in self._sections.items()}

    def _build_project_selector(self) -> QWidget:
        """Kilo workspace switcher card: tile + name/path + chevron."""
        selector = QFrame()
        selector.setObjectName("projectSelector")
        selector.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(selector)
        row.setContentsMargins(10, 8, 8, 8)
        row.setSpacing(10)

        icon = QLabel("▣")
        icon.setObjectName("projectSelectorIcon")
        icon.setFixedSize(32, 32)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setToolTip("Current project folder — click to change")
        icon.mousePressEvent = lambda _e: self.project_open_requested.emit()  # type: ignore[method-assign]
        row.addWidget(icon)

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(1)
        self.project_name_label = QLabel("No project open")
        self.project_name_label.setObjectName("projectSelectorName")
        self.project_name_label.setToolTip("Current project — click to change folder")
        self.project_name_label.mousePressEvent = (  # type: ignore[method-assign]
            lambda _e: self.project_open_requested.emit()
        )
        texts.addWidget(self.project_name_label)
        self.project_path_label = QLabel("Open a folder to get started")
        self.project_path_label.setObjectName("projectSelectorPath")
        self.project_path_label.mousePressEvent = (  # type: ignore[method-assign]
            lambda _e: self.project_open_requested.emit()
        )
        texts.addWidget(self.project_path_label)
        row.addLayout(texts, 1)

        chevron = QToolButton(selector)
        chevron.setObjectName("explorerActionButton")
        chevron.setText("⌄")
        chevron.setToolTip("Change project folder…")
        chevron.setAutoRaise(True)
        chevron.setCursor(Qt.CursorShape.PointingHandCursor)
        chevron.clicked.connect(self.project_open_requested.emit)
        row.addWidget(chevron)
        self._selector = selector
        return selector

    def _section(
        self,
        key: str,
        title: str,
        body: QWidget,
        *,
        expanded: bool = True,
        badge: bool = False,
    ) -> QWidget:
        wrap = QWidget()
        wrap.setObjectName(f"explorerSection_{key}")
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        head_row = QWidget()
        head_row.setObjectName("explorerSectionHeaderRow")
        h = QHBoxLayout(head_row)
        h.setContentsMargins(8, 3, 8, 3)
        h.setSpacing(6)

        btn = QToolButton(head_row)
        btn.setObjectName("explorerSectionHeader")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(f"Toggle {title.title()} section")
        btn.clicked.connect(lambda _checked=False, k=key: self._toggle_section(k))
        h.addWidget(btn)

        badge_label: QLabel | None = None
        if badge:
            badge_label = QLabel("")
            badge_label.setObjectName("explorerBadge")
            badge_label.setToolTip("Changed files in the working tree")
            badge_label.setVisible(False)
            h.addWidget(badge_label)

        h.addStretch(1)
        lay.addWidget(head_row)
        body.setVisible(expanded)
        lay.addWidget(body, 1)
        self._sections[key] = (btn, body, badge_label, title)
        self._refresh_section_header(key)
        return wrap

    def _refresh_section_header(self, key: str) -> None:
        btn, body, _badge, title = self._sections[key]
        chevron = "▾" if body.isVisible() else "▸"
        btn.setText(f"{chevron}  {title}")

    def _expand_section(self, key: str) -> None:
        _btn, body, _badge, _title = self._sections[key]
        body.setVisible(True)
        self._refresh_section_header(key)

    def _toggle_section(self, key: str) -> None:
        _btn, body, _badge, _title = self._sections[key]
        body.setVisible(not body.isVisible())
        self._refresh_section_header(key)
        if body.isVisible():
            self._current_tab = key
            if key == TAB_GIT:
                self.git_provider.refresh(force=True)
            self.tab_changed.emit(key)

    def section_body(self, key: str) -> QWidget | None:
        entry = self._sections.get(key)
        return entry[1] if entry is not None else None

    def section_header(self, key: str) -> QToolButton | None:
        entry = self._sections.get(key)
        return entry[0] if entry is not None else None

    # ------------------------------------------------------------- public
    def switch_tab(self, key: str) -> None:
        """Focus a section: expand it (others stay stacked below/above)."""
        if key not in self._sections:
            key = TAB_FILES
        self._current_tab = key
        self._expand_section(key)
        if key == TAB_GIT:
            self.git_provider.refresh(force=True)
        self.tab_changed.emit(key)

    def current_tab(self) -> str:
        return self._current_tab

    def set_root(self, root: str | list[str]) -> None:
        if isinstance(root, list):
            self._roots = [r or "" for r in root if r]
            primary = self._roots[0] if self._roots else ""
        else:
            primary = root or ""
            self._roots = [primary] if primary else []
        if hasattr(self._search, "set_root"):
            self._search.set_root(root)
        self.git_provider.set_root(root, force=True)
        self._update_project_selector(primary)

    def _update_project_selector(self, root: str) -> None:
        if root:
            path = Path(root)
            self.project_name_label.setText(path.name or str(path))
            parent = str(path.parent) if str(path.parent) not in ("", ".") else root
            self.project_path_label.setText(parent)
        else:
            self.project_name_label.setText("No project open")
            self.project_path_label.setText("Open a folder to get started")
        self.project_name_label.setToolTip(root or "No project open — click to open a folder")
        self._selector.setToolTip(root or "No project open")

    def refresh_git(self) -> None:
        self.git_provider.refresh(force=True)

    # ------------------------------------------------------------ internal
    @Slot(dict)
    def _on_git_status(self, entries: dict) -> None:
        count = len(entries)
        entry = self._sections.get(TAB_GIT)
        if entry is not None and entry[2] is not None:
            entry[2].setText(str(count))
            entry[2].setVisible(count > 0)
