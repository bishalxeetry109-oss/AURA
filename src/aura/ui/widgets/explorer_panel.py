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
    QButtonGroup,
    QEasingCurve,
    QFrame,
    QHBoxLayout,
    QLabel,
    QObject,
    QPainter,
    QRectF,
    QRunnable,
    QSize,
    QSizePolicy,
    Qt,
    QThreadPool,
    QToolButton,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.theme.tokens import muted_color as _muted_color
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.sidebar_3d import paint_glass_slab

TAB_FILES = "files"
TAB_SEARCH = "search"
TAB_GIT = "git"
TAB_DEBUG = "debug"
TAB_EXTENSIONS = "extensions"
TAB_PLAN = "plan"


class _ClickableFrame(QFrame):
    """Focusable frame that behaves like a button for the project selector."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = 0.0
        self._sheen: float | None = None
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(420)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._sheen_anim.finished.connect(self._clear_sheen)

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def _clear_sheen(self) -> None:
        self._sheen = None
        self.update()

    def _animate_hover(self, target: float) -> None:
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(1.0)
        self._sheen = 0.0
        self._sheen_anim.stop()
        self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        paint_glass_slab(
            painter,
            QRectF(self.rect()),
            active_tokens(),
            radius=12.0,
            lift=self._hover,
            pressed=self.isDown() if hasattr(self, "isDown") else False,
            sheen=self._sheen,
            glow=0.25 if self.hasFocus() else 0.0,
        )

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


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
                try:
                    self.signals.done.emit({})
                except RuntimeError:
                    pass
                return
            status = adapter.status()
            entries: dict[str, tuple[str, str]] = {}
            for e in status.entries:
                entries[e.path.replace("\\", "/")] = (e.index_status, e.worktree_status)
            try:
                self.signals.done.emit(entries)
            except RuntimeError:
                pass
        except Exception as exc:
            try:
                self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
            except RuntimeError:
                pass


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
    git_count_changed = Signal(int)

    _TABS = (
        (TAB_FILES, "EXPLORER"),
        (TAB_SEARCH, "SEARCH"),
        (TAB_GIT, "SOURCE CONTROL"),
        (TAB_DEBUG, "RUN AND DEBUG"),
        (TAB_EXTENSIONS, "EXTENSIONS"),
        (TAB_PLAN, "PLAN"),
    )

    # VS Code-style view switcher: icon tabs pick which section is visible.
    _VIEW_TABS = (
        (TAB_FILES, "Explorer (Ctrl+Shift+E)", "folder"),
        (TAB_SEARCH, "Search in files", "search"),
        (TAB_GIT, "Source Control (Ctrl+Shift+G)", "git_branch"),
        (TAB_DEBUG, "Run and Debug (Ctrl+Shift+D)", "play"),
        (TAB_EXTENSIONS, "Extensions (Ctrl+Shift+X)", "extensions"),
        (TAB_PLAN, "Agent plan", "plan"),
    )

    def __init__(
        self,
        files: QWidget,
        search: QWidget,
        git: QWidget,
        parent: QWidget | None = None,
        debug: QWidget | None = None,
        plan: QWidget | None = None,
        extensions: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("explorerPanel")
        self._files = files
        self._search = search
        self._git = git
        self._debug = debug if debug is not None else QWidget()
        self._extensions = extensions if extensions is not None else QWidget()
        self._plan = plan if plan is not None else QWidget()
        self.git_provider = GitStatusProvider(self)
        self._current_tab = TAB_FILES
        self._sections: dict[str, tuple[QToolButton, QWidget, QLabel | None, str]] = {}
        self._wraps: dict[str, QWidget] = {}
        self._view_buttons: dict[str, QToolButton] = {}
        self._view_row: QWidget | None = None
        self._git_badge: QLabel | None = None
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
        self._view_row = self._build_view_switcher()
        layout.addWidget(self._view_row)

        self._files.setMinimumHeight(150)
        self._git.setMinimumHeight(180)
        self._search.setMinimumHeight(130)
        layout.addWidget(self._section(TAB_FILES, "EXPLORER", self._files, expanded=False), 1)
        layout.addWidget(
            self._section(TAB_GIT, "SOURCE CONTROL", self._git, expanded=False, badge=True), 1
        )
        layout.addWidget(
            self._section(TAB_SEARCH, "SEARCH", self._search, expanded=False), 1
        )
        layout.addWidget(
            self._section(TAB_DEBUG, "RUN AND DEBUG", self._debug, expanded=False), 1
        )
        layout.addWidget(
            self._section(TAB_EXTENSIONS, "EXTENSIONS", self._extensions, expanded=False), 1
        )
        self._plan.setMinimumHeight(130)
        layout.addWidget(self._section(TAB_PLAN, "PLAN", self._plan, expanded=False), 1)

        # One view at a time, like the VS Code sidebar.
        self._apply_view(TAB_FILES)

        # Legacy handle: callers/tests that reached for the old tab strip
        # buttons now find the view switcher buttons keyed by tab.
        self._tab_buttons = dict(self._view_buttons)

    def _build_view_switcher(self) -> QWidget:
        """Slim icon tab row — a segmented glass capsule of sidebar views."""
        row = QWidget()
        row.setObjectName("explorerTabRow")
        h = QHBoxLayout(row)
        h.setContentsMargins(8, 5, 8, 5)
        h.setSpacing(3)

        group = QButtonGroup(row)
        group.setExclusive(True)
        for key, tip, icon_name in self._VIEW_TABS:
            btn = QToolButton(row)
            btn.setObjectName("explorerTabButton")
            btn.setProperty("viewIcon", icon_name)
            tab_icon = ui_icon(icon_name, _muted_color(), size=15)
            if not tab_icon.isNull():
                btn.setIcon(tab_icon)
                btn.setIconSize(QSize(15, 15))
            else:
                btn.setText(icon_name)
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setCheckable(True)
            btn.setAutoRaise(True)
            btn.setFixedHeight(26)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            group.addButton(btn)
            btn.clicked.connect(lambda _checked=False, k=key: self.switch_tab(k))
            h.addWidget(btn, 1)
            self._view_buttons[key] = btn

        # Live git change count, mirroring the badge that used to sit in the
        # section header.
        self._git_badge = QLabel("")
        self._git_badge.setObjectName("explorerBadge")
        self._git_badge.setToolTip("Changed files in the working tree")
        self._git_badge.setVisible(False)
        h.addWidget(self._git_badge)

        return row

    def _apply_view(self, key: str) -> None:
        """Show only the selected section's wrap; sync tab button states."""
        if key not in self._sections:
            key = TAB_FILES
        previous = getattr(self, "_current_tab", "")
        self._current_tab = key
        try:
            from aura.ui.motion import stop_animation

            for wrap in self._wraps.values():
                stop_animation(wrap)
        except Exception:
            pass
        for tab_key, wrap in self._wraps.items():
            wrap.setVisible(tab_key == key)
        entry = self._sections.get(key)
        if entry is not None:
            entry[1].setVisible(True)
        for tab_key, btn in self._view_buttons.items():
            btn.setChecked(tab_key == key)
        # Soft cross-fade when the sidebar view actually changes.
        if previous != key:
            try:
                from aura.ui.motion import fade_in

                wrap = self._wraps.get(key)
                if wrap is not None:
                    fade_in(wrap, 150, rise=6)
            except Exception:
                pass

    def _build_project_selector(self) -> QWidget:
        """Workspace folder card: folder tile, project name and path."""
        selector = _ClickableFrame()
        selector.setObjectName("projectSelector")
        selector.setAccessibleName("Change project folder")
        selector.setToolTip("Change project folder")
        selector.setCursor(Qt.CursorShape.PointingHandCursor)
        selector.clicked.connect(self.project_open_requested.emit)
        row = QHBoxLayout(selector)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(8)

        tile = QLabel()
        tile.setObjectName("projectSelectorTile")
        tile.setFixedSize(26, 26)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        folder_pixmap = ui_icon("folder", _muted_color(), size=14).pixmap(14, 14)
        if not folder_pixmap.isNull():
            tile.setPixmap(folder_pixmap)
        else:
            tile.setText("\u25c6")
        row.addWidget(tile, 0, Qt.AlignmentFlag.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(0)
        self.project_name_label = QLabel("No project open")
        self.project_name_label.setObjectName("projectSelectorName")
        self.project_name_label.setToolTip("Current project — click to change folder")
        text_col.addWidget(self.project_name_label)

        # A quiet second line with the parent path keeps the card anchored.
        self.project_path_label = QLabel("Choose a folder")
        self.project_path_label.setObjectName("projectSelectorPath")
        self.project_path_label.setMinimumWidth(0)
        self.project_path_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        text_col.addWidget(self.project_path_label)
        row.addLayout(text_col, 1)

        icon = QLabel()
        icon.setObjectName("projectSelectorIcon")
        icon.setFixedSize(14, 14)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chevron_pixmap = ui_icon("chevron_down", _muted_color(), size=12).pixmap(12, 12)
        if not chevron_pixmap.isNull():
            icon.setPixmap(chevron_pixmap)
        else:
            icon.setText("▾")
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)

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

        head_row = QWidget(wrap)
        head_row.setObjectName("explorerSectionHeaderRow")
        h = QHBoxLayout(head_row)
        h.setContentsMargins(8, 1, 8, 2)
        h.setSpacing(4)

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
        # The view switcher owns which section is visible; individual section
        # headers are retained only for API compatibility and stay detached.
        head_row.setVisible(False)
        body.setVisible(expanded)
        lay.addWidget(body, 1)
        self._sections[key] = (btn, body, badge_label, title)
        self._wraps[key] = wrap
        self._refresh_section_header(key)
        return wrap

    def _refresh_section_header(self, key: str) -> None:
        entry = self._sections.get(key)
        if entry is None or entry[0] is None:
            return
        btn, body, _badge, title = entry
        chevron = "▾" if body.isVisible() else "▸"
        btn.setText(f"{chevron}  {title}")

    def _expand_section(self, key: str) -> None:
        _btn, body, _badge, _title = self._sections[key]
        body.setVisible(True)
        self._refresh_section_header(key)

    def _toggle_section(self, key: str) -> None:
        self.switch_tab(key)

    def section_body(self, key: str) -> QWidget | None:
        entry = self._sections.get(key)
        return entry[1] if entry is not None else None

    def section_header(self, key: str) -> QToolButton | None:
        entry = self._sections.get(key)
        return entry[0] if entry is not None else None

    # ------------------------------------------------------------- public
    def switch_tab(self, key: str) -> None:
        """Switch the visible sidebar view (Explorer / Search / Source Control)."""
        if key not in self._sections:
            key = TAB_FILES
        self._apply_view(key)
        if key == TAB_GIT:
            self.git_provider.refresh(force=True)
        self.tab_changed.emit(key)

    def current_tab(self) -> str:
        return self._current_tab

    def attach_open_editors(self, widget: QWidget) -> None:
        """Insert the VS Code 'Open Editors' section above the file tree."""
        wrap = self._wraps.get(TAB_FILES)
        lay = wrap.layout() if wrap is not None else None
        if lay is not None:
            lay.insertWidget(0, widget)

    def attach_outline(self, widget: QWidget) -> None:
        """Insert the VS Code 'Outline' section below the file tree."""
        wrap = self._wraps.get(TAB_FILES)
        lay = wrap.layout() if wrap is not None else None
        if lay is not None:
            lay.addWidget(widget)

    def attach_timeline(self, widget: QWidget) -> None:
        """Insert the VS Code 'Timeline' section below the Outline."""
        wrap = self._wraps.get(TAB_FILES)
        lay = wrap.layout() if wrap is not None else None
        if lay is not None:
            lay.addWidget(widget)

    def set_view_tabs_visible(self, visible: bool) -> None:
        """Show/hide the inner view switcher.

        When the panel is embedded in a sidebar that owns its own activity
        icons (chat rail), the inner tab row is hidden and views are driven
        externally via :meth:`switch_tab`.
        """
        if self._view_row is not None:
            self._view_row.setVisible(visible)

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
            self.project_name_label.setText((path.name or str(path)).upper())
            parent = str(path.parent) if str(path.parent) not in ("", ".") else root
            self.project_path_label.setText(parent)
        else:
            self.project_name_label.setText("No project open")
            self.project_path_label.setText("Choose a folder")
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
        if self._git_badge is not None:
            self._git_badge.setText(str(count))
            self._git_badge.setVisible(count > 0)
        self.git_count_changed.emit(count)
