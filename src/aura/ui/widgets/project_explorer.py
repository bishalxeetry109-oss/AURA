"""Project explorer: VS Code-style tree with inline editing.

Layout: one compact toolbar (filter box + new file/folder, expand/collapse,
refresh actions), the file tree with chevron branches, and an empty state that
invites opening or creating a project when no workspace is open. The workspace
switcher itself lives in ``ExplorerPanel`` (folder header above this tree).
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from aura.ui.qt import (
    QAction,
    QBrush,
    QColor,
    QDir,
    QEvent,
    QFileSystemModel,
    QFont,
    QFrame,
    QHBoxLayout,
    QKeySequence,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QModelIndex,
    QPainter,
    QRect,
    QRectF,
    QShortcut,
    QSize,
    QSortFilterProxyModel,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    Qt,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.theme.tokens import muted_color
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.file_icons import file_icon, folder_icon, ui_icon
from aura.ui.widgets.sidebar_3d import paint_glass_slab

IGNORED_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".idea", ".vscode", ".next", ".cache",
}


class _ExplorerProxyModel(QSortFilterProxyModel):
    """Hide unwanted directories and decorate rows with git status.

    The status map (set via ``set_git_status``) maps repo-relative paths to
    ``(index_status, worktree_status)`` pairs. Matching rows get a status
    letter suffix, a status color, and an extended tooltip.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setRecursiveFilteringEnabled(True)
        self._git_status: dict[str, tuple[str, str]] = {}
        self._root = ""
        self._tokens: dict = DEFAULT_TOKENS
        self._sort_order = "name"

    def set_sort_order(self, order: str) -> None:
        self._sort_order = order if order in ("name", "type", "modified") else "name"
        self.invalidate()

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        model = self.sourceModel()
        if model is None:
            return super().lessThan(left, right)
        left_info = model.fileInfo(left)
        right_info = model.fileInfo(right)
        if left_info.isDir() != right_info.isDir():
            return left_info.isDir()
        if self._sort_order == "type":
            left_type = "dir" if left_info.isDir() else left_info.suffix().lower()
            right_type = "dir" if right_info.isDir() else right_info.suffix().lower()
            if left_type != right_type:
                return left_type < right_type
        elif self._sort_order == "modified":
            left_time = left_info.lastModified()
            right_time = right_info.lastModified()
            if left_time != right_time:
                return left_time > right_time
        return left_info.fileName().lower() < right_info.fileName().lower()

    def set_root(self, root: str) -> None:
        self._root = root or ""

    def set_tokens(self, tokens: dict) -> None:
        self._tokens = tokens

    def set_git_status(self, status: dict[str, tuple[str, str]]) -> None:
        self._git_status = status
        self.invalidate()

    def _status_for(self, file_path: str) -> tuple[str, str] | None:
        if not self._git_status or not self._root:
            return None
        try:
            rel = os.path.relpath(file_path, self._root).replace("\\", "/")
        except ValueError:
            return None
        return self._git_status.get(rel)

    @staticmethod
    def _letters(entry: tuple[str, str]) -> str:
        index_status, worktree_status = entry
        letters = ""
        if index_status not in (" ", "?"):
            letters += index_status
        if worktree_status not in (" ",):
            letters += "??" if worktree_status == "?" else worktree_status
        return letters

    def _color_for(self, entry: tuple[str, str]) -> QColor | None:
        index_status, worktree_status = entry
        tokens = self._tokens
        if index_status == "D" or worktree_status == "D":
            color = tokens.get("error")
        elif index_status in ("A", "C"):
            color = tokens.get("success")
        elif index_status == "?" or worktree_status == "?":
            color = tokens.get("text_muted")
        else:
            color = tokens.get("warning")
        return QColor(color) if color else None

    def data(self, index: QModelIndex, role: int = 256):  # Qt.ItemDataRole.DisplayRole
        if not index.isValid() or index.column() != 0:
            return super().data(index, role)
        file_path = self.sourceModel().filePath(self.mapToSource(index))
        entry = self._status_for(file_path)
        if entry is None:
            if role == Qt.ItemDataRole.FontRole and Path(file_path).is_dir():
                font = QFont()
                font.setBold(True)
                return font
            return super().data(index, role)
        letters = self._letters(entry)
        if role == Qt.ItemDataRole.DisplayRole and letters:
            return f"{super().data(index, role)}  {letters}"
        if role == Qt.ItemDataRole.ForegroundRole:
            color = self._color_for(entry)
            if color is not None:
                return color
        if role == Qt.ItemDataRole.ToolTipRole and letters:
            base = super().data(index, role)
            return f"{base}\nGit: {letters}"
        if role == Qt.ItemDataRole.FontRole and Path(file_path).is_dir():
            font = QFont()
            font.setBold(True)
            return font
        return super().data(index, role)

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if model is None:
            return True
        idx = model.index(source_row, 0, source_parent)
        name = model.fileName(idx)
        if name in IGNORED_DIRS:
            return False
        return super().filterAcceptsRow(source_row, source_parent)


def _paint_depth_gutter(painter: QPainter, rect: QRect, depth: int, indent: int, tokens: dict) -> None:
    """Shade nested tree gutters so depth reads as layered sheets, not lines."""
    if depth <= 0:
        return
    surface = QColor(tokens.get("surface_alt") or tokens.get("panel") or "#1f2026")
    for level in range(depth):
        right = rect.left() - 4.0 - level * indent
        left = max(4.0, right - indent)
        if right <= left + 1.5:
            continue
        shade = QColor(surface)
        shade.setAlphaF(0.11 if level % 2 == 0 else 0.06)
        painter.fillRect(
            QRectF(left + 1.0, rect.top() + 0.5, right - left - 2.0, rect.height() - 1.0),
            shade,
        )


class _ExplorerItemDelegate(QStyledItemDelegate):
    """Paints VS Code-style rows: per-type icon, hover and selection."""

    ROW_HEIGHT = 24
    ICON_X = 2
    TEXT_X = 22

    def __init__(self, tree: QTreeView, proxy, model: QFileSystemModel, parent=None) -> None:
        super().__init__(parent)
        self._tree = tree
        self._proxy = proxy
        self._model = model
        self._tokens: dict = DEFAULT_TOKENS

    def set_tokens(self, tokens: dict) -> None:
        self._tokens = tokens

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().initStyleOption(option, index)
        try:
            src = self._proxy.mapToSource(index)
            path = self._model.filePath(src)
            is_dir = self._model.isDir(src)
        except Exception:
            return
        expanded = bool(is_dir and self._tree.isExpanded(index))
        option.icon = folder_icon(expanded) if is_dir else file_icon(path)
        option.decorationSize = QSize(14, 14)

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        return QSize(0, self.ROW_HEIGHT)

    def _depth(self, index: QModelIndex) -> int:
        depth = 0
        parent = index.parent()
        root = self._tree.rootIndex()
        while parent.isValid() and parent != root:
            depth += 1
            parent = parent.parent()
        return depth

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        tokens = self._tokens
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        depth = self._depth(index)
        _paint_depth_gutter(painter, rect, depth, max(6, self._tree.indentation()), tokens)
        if selected or hovered:
            row_width = max(0.0, float(self._tree.viewport().width() - 10))
            row_rect = QRectF(4, rect.top() + 1.5, row_width, rect.height() - 2.0)
            paint_glass_slab(
                painter,
                row_rect,
                tokens,
                radius=8.0,
                lift=1.0 if hovered and not selected else 0.0,
                active=selected,
                sheen=0.5 if hovered and not selected else None,
            )

        try:
            src = self._proxy.mapToSource(index)
            path = self._model.filePath(src)
            is_dir = self._model.isDir(src)
        except Exception:
            painter.restore()
            return
        expanded = bool(is_dir and self._tree.isExpanded(index))
        center_y = rect.center().y()

        if depth > 0:
            painter.setPen(QColor(tokens.get("border") or tokens.get("border_subtle") or "#2a2d2e"))
            indent = max(6, self._tree.indentation())
            guide_x = rect.left() - 4
            for _ in range(depth):
                if guide_x > 4:
                    painter.drawLine(guide_x, rect.top(), guide_x, rect.bottom())
                guide_x -= indent

        icon = folder_icon(expanded, 16) if is_dir else file_icon(path, 16)
        icon_rect = QRect(rect.left() + self.ICON_X, center_y - 8, 16, 16)
        icon.paint(painter, icon_rect)

        color: QColor | None = None
        foreground = index.data(Qt.ItemDataRole.ForegroundRole)
        if isinstance(foreground, QBrush):
            color = foreground.color()
        elif isinstance(foreground, QColor):
            color = foreground
        if color is None:
            color = QColor(tokens.get("text") or "#c7ccd1")
        painter.setPen(color)
        font = QFont(option.font)
        if is_dir:
            font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        text_rect = QRect(
            rect.left() + self.TEXT_X,
            rect.top(),
            max(0, rect.width() - self.TEXT_X - 6),
            rect.height(),
        )
        elided = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, text_rect.width())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
        painter.restore()


class ProjectExplorer(QWidget):
    file_open_requested = Signal(str)
    file_preview_requested = Signal(str)  # single-click preview tab
    file_split_requested = Signal(str)  # open in the side editor group
    find_in_folder_requested = Signal(str)  # scope search to a folder
    file_created = Signal(str)
    file_renamed = Signal(str, str)  # old_path, new_path
    file_deleted = Signal(str)
    project_open_requested = Signal()
    project_create_requested = Signal()
    file_context_requested = Signal(str)  # send a file as context to the agent chat
    compare_select_requested = Signal(str)  # mark a file as the compare source
    compare_with_requested = Signal(str)  # compare this file against the marked source
    sort_order_changed = Signal(str)  # explorer sort order: name / type / modified
    open_in_terminal_requested = Signal(str)  # open the terminal at a directory
    workspace_folder_removed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root = ""
        self._roots: list[str] = []
        self._folder_chips: dict[str, QToolButton] = {}
        self._git_provider = None
        self._inline_editor: QLineEdit | None = None
        self._inline_mode = ""
        self._inline_target: Path | None = None
        self._build_ui()
        self._install_shortcuts()

    # ── UI construction ───────────────────────────────────────────────
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Workspace name lives in the ExplorerPanel project selector; this
        # label is kept (hidden) as the canonical name store for set_root.
        self.workspace_label = QLabel("No project open")
        self.workspace_label.setObjectName("explorerWorkspaceName")
        self.workspace_label.setVisible(False)

        self.folder_strip = self._build_folder_strip()
        layout.addWidget(self.folder_strip)

        # ── Toolbar: filter well over a quiet action strip ────────────
        toolbar = QWidget()
        toolbar.setObjectName("explorerFilterBar")
        self.toolbar = toolbar
        tb = QVBoxLayout(toolbar)
        tb.setContentsMargins(8, 5, 8, 4)
        tb.setSpacing(4)

        self.filter_edit = QLineEdit()
        self.filter_edit.setObjectName("explorerFilterInput")
        self.filter_edit.setPlaceholderText("Filter files…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._on_filter_changed)
        self.filter_edit.installEventFilter(self)
        tb.addWidget(self.filter_edit)

        actions_row = QFrame(toolbar)
        actions_row.setObjectName("explorerActionBar")
        actions = QHBoxLayout(actions_row)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(2)

        self._themed_buttons: list[tuple[QToolButton, str]] = []

        def add_action(icon_name: str, tip: str, handler) -> QToolButton:
            btn = QToolButton(actions_row)
            btn.setObjectName("explorerActionButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setAutoRaise(True)
            btn.setFixedSize(22, 22)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            btn.setIconSize(QSize(12, 12))
            color = muted_color()
            icon = ui_icon(icon_name, color, size=12)
            if icon.isNull():
                btn.setText(icon_name)
            else:
                btn.setIcon(icon)
                self._themed_buttons.append((btn, icon_name))
            btn.clicked.connect(lambda _checked=False: handler())
            actions.addWidget(btn)
            return btn

        add_action("new_file", "New file", self._new_file_action)
        add_action("new_folder", "New folder", self._new_folder_action)
        add_action("refresh", "Refresh explorer", self.refresh)
        add_action("collapse_all", "Collapse all folders", self._collapse_all)
        add_action("expand_all", "Expand all folders", lambda: self.tree.expandAll())

        self._sort_order = "name"
        sort_btn = QToolButton(actions_row)
        sort_btn.setObjectName("explorerActionButton")
        sort_btn.setToolTip("Sort explorer files")
        sort_btn.setAccessibleName("Sort explorer files")
        sort_btn.setAutoRaise(True)
        sort_btn.setFixedSize(22, 22)
        sort_btn.setText("\u21c5")
        sort_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        sort_menu = QMenu(sort_btn)
        self._sort_actions: dict[str, QAction] = {}
        for key, label in (("name", "Name"), ("type", "Type"), ("modified", "Modified")):
            action = sort_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(key == "name")
            action.triggered.connect(lambda _checked=False, k=key: self.set_sort_order(k, announce=True))
            self._sort_actions[key] = action
        sort_btn.setMenu(sort_menu)
        actions.addWidget(sort_btn)
        actions.addStretch(1)
        tb.addWidget(actions_row)
        layout.addWidget(toolbar)

        self.model = QFileSystemModel(self)
        self.model.setRootPath("")
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)

        self.proxy = _ExplorerProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(0)

        self.tree = QTreeView()
        self.tree.setObjectName("explorerTree")
        self.tree.setModel(self.proxy)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setIndentation(14)
        self.tree.setIconSize(QSize(14, 14))
        self.tree.setUniformRowHeights(True)
        self.tree.setMouseTracking(True)
        self._delegate = _ExplorerItemDelegate(self.tree, self.proxy, self.model, self.tree)
        self.tree.setItemDelegate(self._delegate)
        self.tree.setAnimated(True)
        self.tree.setAllColumnsShowFocus(False)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        for col in range(1, 4):
            self.tree.hideColumn(col)
        self.tree.doubleClicked.connect(self._on_double_clicked)
        self.tree.activated.connect(self._on_double_clicked)
        self.tree.clicked.connect(self._on_clicked)
        self.tree.setExpandsOnDoubleClick(True)
        layout.addWidget(self.tree, 1)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._scroll_shade = ScrollEdgeShade(self.tree)
        self.filter_empty = DepthEmptyState(
            "search",
            "No matching files",
            "Try a broader filter or clear the search.",
            parent=self.tree.viewport(),
            emblem_size=44,
        )
        self.filter_empty.hide()
        self.tree.viewport().installEventFilter(self)

        # ── Empty state (no project open) ─────────────────────────────
        self.empty_state = QFrame()
        self.empty_state.setObjectName("explorerEmpty")
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setContentsMargins(12, 16, 12, 16)
        empty_layout.setSpacing(8)
        empty_layout.addStretch(1)
        from aura.ui.widgets.premium_pages import AuroraEmblem, DepthButton, GradientTextLabel

        self.empty_emblem = AuroraEmblem("folder", size=64)
        self.empty_emblem.setObjectName("explorerEmptyEmblem")
        empty_layout.addWidget(self.empty_emblem, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_title = GradientTextLabel(
            "No project open",
            pixel_size=17,
            align=Qt.AlignmentFlag.AlignHCenter,
        )
        empty_title.setObjectName("explorerEmptyTitle")
        self.empty_title = empty_title
        empty_layout.addWidget(empty_title, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_hint = QLabel("Open a folder or create a new project to browse its files here.")
        empty_hint.setObjectName("explorerEmptyHint")
        empty_hint.setWordWrap(True)
        empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_hint)
        open_btn = DepthButton("Open Project…", variant="primary")
        open_btn.setObjectName("explorerEmptyButton")
        open_btn.setProperty("primary", True)
        open_btn.set_pulse(True)
        open_btn.clicked.connect(self.project_open_requested.emit)
        empty_layout.addWidget(open_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        create_btn = DepthButton("New Project…", variant="secondary")
        create_btn.setObjectName("explorerEmptyButton")
        create_btn.setProperty("secondary", True)
        create_btn.clicked.connect(self.project_create_requested.emit)
        empty_layout.addWidget(create_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        self._empty_buttons = (open_btn, create_btn)
        empty_layout.addStretch(2)
        layout.addWidget(self.empty_state, 1)
        self._show_root("")

    def _install_shortcuts(self) -> None:
        rename_sc = QShortcut(QKeySequence(Qt.Key.Key_F2), self.tree)
        rename_sc.setContext(Qt.ShortcutContext.WidgetShortcut)
        rename_sc.activated.connect(self._rename_selected)
        delete_sc = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.tree)
        delete_sc.setContext(Qt.ShortcutContext.WidgetShortcut)
        delete_sc.activated.connect(self._delete_selected)
        new_file_sc = QShortcut(QKeySequence("Ctrl+N"), self.tree)
        new_file_sc.setContext(Qt.ShortcutContext.WidgetShortcut)
        new_file_sc.activated.connect(self._new_file_action)
        side_sc = QShortcut(QKeySequence("Ctrl+Return"), self.tree)
        side_sc.setContext(Qt.ShortcutContext.WidgetShortcut)
        side_sc.activated.connect(self._open_selected_to_side)

    def _open_selected_to_side(self) -> None:
        path = self._selected_path()
        if path and Path(path).is_file():
            self.file_split_requested.emit(path)

    def set_sort_order(self, order: str, *, announce: bool = False) -> None:
        """Sort the explorer tree by name, type or modified date (dirs first)."""
        order = order if order in ("name", "type", "modified") else "name"
        self._sort_order = order
        proxy = getattr(self, "proxy", None)
        if proxy is not None:
            proxy.set_sort_order(order)
        tree = getattr(self, "tree", None)
        if tree is not None:
            tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        for key, action in getattr(self, "_sort_actions", {}).items():
            action.setChecked(key == order)
        if announce:
            self.sort_order_changed.emit(order)

    # ── root / theme ──────────────────────────────────────────────────
    def _build_folder_strip(self) -> QWidget:
        strip = QWidget(self)
        strip.setObjectName("workspaceFolders")
        strip.setVisible(False)
        lay = QHBoxLayout(strip)
        lay.setContentsMargins(6, 3, 6, 3)
        lay.setSpacing(3)
        strip._layout = lay  # type: ignore[attr-defined]
        return strip

    def set_roots(self, roots: list[str] | str) -> None:
        """Show one or more workspace folders (multi-root workspace)."""
        if isinstance(roots, str):
            roots = [roots] if roots else []
        clean: list[str] = []
        for root in roots:
            if root and str(root) not in clean:
                clean.append(str(root))
        self._roots = clean
        self._rebuild_folder_strip()
        target = self._root if self._root in clean else (clean[0] if clean else "")
        self._show_root(target)

    def set_root(self, path: str) -> None:
        self.set_roots([path] if path else [])

    def _show_root(self, path: str) -> None:
        self._root = path
        self.proxy.set_root(path)
        src_index = self.model.setRootPath(path)
        proxy_index = self.proxy.mapFromSource(src_index)
        self.tree.setRootIndex(proxy_index)
        has_project = bool(path)
        self.workspace_label.setText(Path(path).name if has_project else "No project open")
        self.tree.setVisible(has_project)
        toolbar = getattr(self, "toolbar", None)
        if toolbar is not None:
            toolbar.setVisible(has_project)
        self.empty_state.setVisible(not has_project)
        self._sync_filter_empty()
        for root, chip in self._folder_chips.items():
            chip.setChecked(root == path)

    def _rebuild_folder_strip(self) -> None:
        lay = self.folder_strip.layout()
        while lay.count():
            item = lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._folder_chips.clear()
        for root in self._roots:
            chip = QToolButton(self.folder_strip)
            chip.setObjectName("workspaceFolderChip")
            chip.setText(Path(root).name or root)
            chip.setToolTip(root)
            chip.setCheckable(True)
            chip.setAutoRaise(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            chip.customContextMenuRequested.connect(
                lambda _pos, r=root: self._folder_chip_menu(r)
            )
            chip.clicked.connect(lambda _checked=False, r=root: self._show_root(r))
            lay.addWidget(chip)
            self._folder_chips[root] = chip
        lay.addStretch(1)
        self.folder_strip.setVisible(len(self._roots) > 1)

    def _folder_chip_menu(self, root: str) -> None:
        menu = QMenu(self)
        remove = menu.addAction("Remove Folder from Workspace")
        if remove is not None:
            remove.triggered.connect(
                lambda _checked=False, r=root: self.workspace_folder_removed.emit(r)
            )
            remove.setEnabled(len(self._roots) > 1)
        menu.exec(self.cursor().pos())

    def workspace_roots(self) -> list[str]:
        return list(self._roots)

    def set_git_provider(self, provider) -> None:
        """Subscribe to a GitStatusProvider for tree status decorations."""
        self._git_provider = provider
        provider.updated.connect(self._apply_git_status)
        self._apply_git_status(provider.status())

    def _apply_git_status(self, status: dict) -> None:
        self.proxy.set_git_status(status)

    def apply_theme(self, tokens: dict) -> None:
        self.proxy.set_tokens(tokens)
        self.proxy.invalidate()
        self._delegate.set_tokens(tokens)
        self.tree.viewport().update()
        emblem = getattr(self, "empty_emblem", None)
        if emblem is not None:
            emblem.set_tokens(tokens)
        for button in getattr(self, "_empty_buttons", ()):
            button.set_tokens(tokens)
        color = str(tokens.get("text_muted") or "#8b8e96")
        for btn, icon_name in getattr(self, "_themed_buttons", []):
            icon = ui_icon(icon_name, color, size=12)
            if not icon.isNull():
                btn.setIcon(icon)

    def set_motion_enabled(self, enabled: bool) -> None:
        emblem = getattr(self, "empty_emblem", None)
        if emblem is not None:
            emblem.set_animated(bool(enabled))
        for button in getattr(self, "_empty_buttons", ()):
            button.set_animated(bool(enabled))
        title = getattr(self, "empty_title", None)
        if title is not None:
            title.set_animated(bool(enabled))

    def reveal_path(self, path: str) -> None:
        """Expand and select a workspace path in the tree (e.g. active editor file)."""
        if not self._root or not path:
            return
        if path not in self._root and not str(path).startswith(self._root + os.sep):
            for root in self._roots:
                if str(path) == root or str(path).startswith(root + os.sep):
                    self._show_root(root)
                    break
        try:
            resolved = Path(path).resolve()
            src = self.model.index(str(resolved))
        except Exception:
            return
        if not src.isValid():
            return
        # Expand ancestors so the target is visible.
        ancestor = src.parent()
        chain: list[QModelIndex] = []
        while ancestor.isValid():
            chain.append(ancestor)
            ancestor = ancestor.parent()
        for anc in reversed(chain):
            self.tree.expand(self.proxy.mapFromSource(anc))
        proxy_idx = self.proxy.mapFromSource(src)
        if proxy_idx.isValid():
            self.tree.setCurrentIndex(proxy_idx)
            self.tree.scrollTo(proxy_idx)

    # ── selection helpers ─────────────────────────────────────────────
    def _src_index(self, index: QModelIndex) -> QModelIndex:
        return self.proxy.mapToSource(index)

    def _file_path(self, index: QModelIndex) -> str:
        return self.model.filePath(self._src_index(index))

    def _selected_path(self) -> str | None:
        indexes = self.tree.selectedIndexes()
        if not indexes:
            return self._root or None
        return self._file_path(indexes[0])

    def _on_filter_changed(self, text: str) -> None:
        self.proxy.setFilterFixedString(text)
        self._sync_filter_empty()

    def _sync_filter_empty(self) -> None:
        state = getattr(self, "filter_empty", None)
        if state is None:
            return
        query = self.filter_edit.text().strip()
        no_matches = bool(query) and bool(self._root) and self.proxy.rowCount(self.tree.rootIndex()) == 0
        if not no_matches:
            state.hide()
            return
        self._position_filter_empty()
        state.show()
        state.raise_()

    def _position_filter_empty(self) -> None:
        state = getattr(self, "filter_empty", None)
        if state is None:
            return
        viewport = self.tree.viewport()
        width = max(170, min(300, viewport.width() - 20))
        height = min(140, max(112, viewport.height() - 12))
        x = (viewport.width() - width) // 2
        y = max(4, (viewport.height() - height) // 2 - 8)
        state.setGeometry(x, y, width, height)

    def _on_clicked(self, index: QModelIndex) -> None:
        """Single-click a file to open it in a preview tab (VS Code)."""
        if not index.isValid():
            return
        path = self._file_path(index)
        if path and Path(path).is_file():
            self.file_preview_requested.emit(path)

    def _on_double_clicked(self, index: QModelIndex) -> None:
        path = self._file_path(index)
        if Path(path).is_file():
            self.file_open_requested.emit(path)

    # ── toolbar actions ───────────────────────────────────────────────
    def _new_file_action(self) -> None:
        self._begin_inline_create(file=True)

    def _new_folder_action(self) -> None:
        self._begin_inline_create(file=False)

    def _collapse_all(self) -> None:
        self.tree.collapseAll()

    def _rename_selected(self) -> None:
        indexes = self.tree.selectedIndexes()
        if indexes:
            self._begin_inline_rename(indexes[0])

    def _delete_selected(self) -> None:
        path = self._selected_path()
        if path and Path(path) != Path(self._root):
            self._delete_item(path)

    # ── inline editing ────────────────────────────────────────────────
    def _begin_inline_rename(self, index: QModelIndex) -> None:
        path = Path(self._file_path(index))
        if not path.exists() or path == Path(self._root):
            return
        self.tree.scrollTo(index)
        self._start_inline_editor(index, path.name, "rename", path)

    def _begin_inline_create(self, file: bool) -> None:
        if not self._root:
            return
        base = self._selected_path() or self._root
        base_path = Path(base)
        parent = base_path if base_path.is_dir() else base_path.parent
        if not str(parent).startswith(str(Path(self._root).resolve())):
            parent = Path(self._root).resolve()

        # Find or create the proxy index for the parent so the editor
        # appears on the right row, then expand it.
        parent_src = self.model.index(str(parent.resolve()))
        if not parent_src.isValid():
            return
        parent_proxy = self.proxy.mapFromSource(parent_src)
        if parent_proxy.isValid():
            self.tree.expand(parent_proxy)
            self.tree.scrollTo(parent_proxy)
            anchor = parent_proxy
        else:
            anchor = self.tree.rootIndex()

        default = "untitled.txt" if file else "new-folder"
        self._start_inline_editor(anchor, default, "new_file" if file else "new_dir", parent)

    def _start_inline_editor(self, anchor: QModelIndex, initial: str, mode: str, target: Path) -> None:
        """Show a QLineEdit overlay on the tree row for create/rename."""
        self._cancel_inline_editor()
        rect = self.tree.visualRect(anchor)
        if rect.height() <= 0:
            rect = self.tree.visualRect(self.tree.rootIndex())
        editor = QLineEdit(self.tree.viewport())
        editor.setObjectName("explorerInlineEdit")
        editor.setText(initial)
        editor.selectAll()
        editor.setFrame(False)
        indent = 24 if anchor.isValid() else 8
        editor.setGeometry(rect.adjusted(indent, 0, -4, 0))
        editor.show()
        editor.raise_()
        editor.setFocus()
        editor.returnPressed.connect(lambda: self._commit_inline_editor())
        editor.installEventFilter(self)
        self._inline_editor = editor
        self._inline_mode = mode
        self._inline_target = target

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt naming)
        inline_editor = getattr(self, "_inline_editor", None)
        if obj is not None and obj == inline_editor and event.type() == event.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self._cancel_inline_editor()
                return True
        tree = getattr(self, "tree", None)
        filter_edit = getattr(self, "filter_edit", None)
        if tree is not None and obj is tree.viewport() and event.type() == QEvent.Type.Resize:
            self._position_filter_empty()
        if (
            tree is not None
            and filter_edit is not None
            and obj is filter_edit
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
        ):
            if filter_edit.text():
                filter_edit.clear()
            tree.setFocus()
            return True
        return super().eventFilter(obj, event)

    def _commit_inline_editor(self) -> None:
        editor, mode, target = self._inline_editor, self._inline_mode, self._inline_target
        name = editor.text().strip() if editor is not None else ""
        self._teardown_inline_editor()
        if editor is None or mode == "" or target is None:
            return
        if not name or name in (".", "..") or any(ch in name for ch in '/\\'):
            return
        if mode == "rename":
            new_path = target.with_name(name)
            if new_path.exists():
                QMessageBox.warning(self, "Already exists", f"{new_path} already exists.")
                return
            try:
                target.rename(new_path)
            except OSError as exc:
                QMessageBox.critical(self, "Error", str(exc))
                return
            self.file_renamed.emit(str(target), str(new_path))
        elif mode == "new_file":
            new_path = target / name
            if new_path.exists():
                QMessageBox.warning(self, "Already exists", f"{new_path} already exists.")
                return
            try:
                new_path.parent.mkdir(parents=True, exist_ok=True)
                new_path.write_text("", encoding="utf-8")
            except OSError as exc:
                QMessageBox.critical(self, "Error", str(exc))
                return
            self.refresh()
            self.file_created.emit(str(new_path))
            self.file_open_requested.emit(str(new_path))
        elif mode == "new_dir":
            new_path = target / name
            if new_path.exists():
                QMessageBox.warning(self, "Already exists", f"{new_path} already exists.")
                return
            try:
                new_path.mkdir(parents=True)
            except OSError as exc:
                QMessageBox.critical(self, "Error", str(exc))
                return
            self.refresh()
            self.file_created.emit(str(new_path))

    def _cancel_inline_editor(self) -> None:
        self._teardown_inline_editor()

    def _teardown_inline_editor(self) -> None:
        if self._inline_editor is not None:
            editor = self._inline_editor
            self._inline_editor = None
            self._inline_mode = ""
            self._inline_target = None
            editor.deleteLater()

    # ── context menu ──────────────────────────────────────────────────
    def _on_context_menu(self, pos) -> None:
        index = self.tree.indexAt(pos)
        path = self._file_path(index) if index.isValid() else self._root
        if not path:
            return
        is_file = index.isValid() and Path(path).is_file()
        is_dir = index.isValid() and Path(path).is_dir()

        menu = QMenu(self)
        if is_file:
            menu.addAction("Open", lambda: self.file_open_requested.emit(path))
            side_action = menu.addAction(
                "Open to the Side", lambda: self.file_split_requested.emit(path)
            )
            side_action.setShortcut(QKeySequence("Ctrl+Enter"))
            menu.addAction("Add to Agent Chat", lambda: self.file_context_requested.emit(path))
            menu.addAction("Select for Compare", lambda: self.compare_select_requested.emit(path))
            menu.addAction("Compare with Selected", lambda: self.compare_with_requested.emit(path))
            menu.addSeparator()
        menu.addAction("New File...", lambda: self._begin_inline_create_at(path, file=True))
        menu.addAction("New Folder...", lambda: self._begin_inline_create_at(path, file=False))
        if index.isValid():
            menu.addSeparator()
            menu.addAction("Rename…  (F2)", lambda: self._begin_inline_rename(index))
            menu.addAction("Duplicate", lambda: self._duplicate_item(path))
            menu.addAction("Delete  (Del)", lambda: self._delete_item(path))
            menu.addSeparator()
            stage = menu.addAction("Stage in Git", lambda: self._stage_path(path))
            stage.setEnabled(self._git_provider is not None)
            menu.addSeparator()
            copy_rel = menu.addAction("Copy Relative Path", lambda: self._copy_path(path, relative=True))
            copy_rel.setEnabled(bool(self._root))
            menu.addAction("Copy Path", lambda: self._copy_path(path, relative=False))
            if is_dir:
                menu.addAction("Open in Terminal", lambda: self.open_in_terminal_requested.emit(path))
                menu.addAction(
                    "Find in Folder…",
                    lambda: self.find_in_folder_requested.emit(path),
                )
        menu.addAction("Reveal in File Manager", lambda: self._reveal(path))
        menu.addSeparator()
        menu.addAction("Refresh", self.refresh)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _begin_inline_create_at(self, base_path: str, file: bool) -> None:
        """Inline-create anchored at an explicit path (used by the context menu)."""
        if not self._root:
            return
        base_path = Path(base_path) if base_path else Path(self._root)
        parent = base_path if base_path.is_dir() else base_path.parent
        parent_src = self.model.index(str(parent.resolve()))
        if not parent_src.isValid():
            return
        parent_proxy = self.proxy.mapFromSource(parent_src)
        if parent_proxy.isValid():
            self.tree.expand(parent_proxy)
            self.tree.scrollTo(parent_proxy)
            anchor = parent_proxy
        else:
            anchor = self.tree.rootIndex()
        default = "untitled.txt" if file else "new-folder"
        self._start_inline_editor(anchor, default, "new_file" if file else "new_dir", parent)

    def _duplicate_item(self, path: str) -> None:
        target = Path(path)
        stem, suffix = target.stem, target.suffix
        candidate = target.with_name(f"{stem} copy{suffix}")
        counter = 1
        while candidate.exists():
            candidate = target.with_name(f"{stem} copy {counter}{suffix}")
            counter += 1
        try:
            if target.is_dir():
                shutil.copytree(target, candidate)
            else:
                shutil.copy2(target, candidate)
        except OSError as exc:
            QMessageBox.critical(self, "Error", str(exc))
            return
        self.refresh()
        self.file_created.emit(str(candidate))

    def _stage_path(self, path: str) -> None:
        provider = getattr(self, "_git_provider", None)
        if provider is None:
            return
        try:
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(self._root)
            if not adapter.is_repo():
                return
            rel = os.path.relpath(path, self._root).replace("\\", "/")
            adapter.stage([rel])
            provider.refresh(force=True)
        except Exception as exc:
            QMessageBox.critical(self, "Git", f"Could not stage file: {exc}")

    def _copy_path(self, path: str, relative: bool = False) -> None:
        from aura.ui.qt import QClipboard, QGuiApplication

        text = path
        if relative and self._root:
            try:
                text = os.path.relpath(path, self._root).replace("\\", "/")
            except ValueError:
                text = path
        QGuiApplication.clipboard().setText(text, QClipboard.Mode.Clipboard)

    def _reveal(self, path: str) -> None:
        import subprocess

        if os.name == "nt":
            subprocess.run(["explorer", "/select,", str(Path(path).resolve())])
        else:
            subprocess.run(["open", "-R", str(Path(path).resolve())])

    def refresh(self) -> None:
        self.model.setRootPath("")
        if self._root:
            self.set_root(self._root)
        else:
            self.set_root("")
