"""Project explorer: Kilo/VS Code-style tree with inline editing.

Layout: compact action bar (new file/folder, expand/collapse, refresh),
filter bar, tree, and an empty state that invites opening or creating a
project when no workspace is open. The workspace switcher itself lives in
``ExplorerPanel`` (project selector card above this tree).
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from aura.ui.qt import (
    QColor,
    QDir,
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
    QPushButton,
    QShortcut,
    QSize,
    QSortFilterProxyModel,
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
from aura.ui.widgets.file_icons import file_icon, folder_icon, ui_icon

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


class _ExplorerItemDelegate(QStyledItemDelegate):
    """Paints VS Code-style per-type file/folder icons on tree rows."""

    def __init__(self, tree: QTreeView, proxy, model: QFileSystemModel, parent=None) -> None:
        super().__init__(parent)
        self._tree = tree
        self._proxy = proxy
        self._model = model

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
        option.decorationSize = QSize(20, 20)


class ProjectExplorer(QWidget):
    file_open_requested = Signal(str)
    file_created = Signal(str)
    file_renamed = Signal(str, str)  # old_path, new_path
    file_deleted = Signal(str)
    project_open_requested = Signal()
    project_create_requested = Signal()
    file_context_requested = Signal(str)  # send a file as context to the agent chat
    open_in_terminal_requested = Signal(str)  # open the terminal at a directory

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root = ""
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

        # ── Compact action bar (Kilo/VS Code tree actions) ────────────
        actions_row = QFrame()
        actions_row.setObjectName("explorerActionBar")
        actions = QHBoxLayout(actions_row)
        actions.setContentsMargins(8, 1, 8, 1)
        actions.setSpacing(1)

        self._themed_buttons: list[tuple[QToolButton, str]] = []

        def add_action(icon_name: str, tip: str, handler) -> QToolButton:
            btn = QToolButton(actions_row)
            btn.setObjectName("explorerActionButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setAutoRaise(True)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            btn.setIconSize(QSize(16, 16))
            color = str(DEFAULT_TOKENS.get("text_muted") or "#8b8e96")
            icon = ui_icon(icon_name, color)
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
        actions.addStretch(1)
        add_action("expand_all", "Expand all folders", lambda: self.tree.expandAll())
        add_action("collapse_all", "Collapse all folders", self._collapse_all)
        add_action("refresh", "Refresh explorer", self.refresh)
        add_action("open_folder", "Open project folder…", self.project_open_requested.emit)
        layout.addWidget(actions_row)

        # ── Filter bar ────────────────────────────────────────────────
        self.filter_edit = QLineEdit()
        self.filter_edit.setObjectName("searchBar")
        self.filter_edit.setPlaceholderText("Filter files…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._on_filter_changed)
        filter_wrapper = QWidget()
        filter_wrapper.setObjectName("explorerFilterBar")
        from aura.ui.qt import QHBoxLayout as _HBox
        fw = _HBox(filter_wrapper)
        fw.setContentsMargins(8, 4, 8, 4)
        fw.addWidget(self.filter_edit)
        layout.addWidget(filter_wrapper)

        self.model = QFileSystemModel(self)
        self.model.setRootPath("")
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)

        self.proxy = _ExplorerProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(0)

        self.tree = QTreeView()
        self.tree.setObjectName("explorerTree")
        self.tree.setModel(self.proxy)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(12)
        self.tree.setIconSize(QSize(16, 16))
        self.tree.setUniformRowHeights(True)
        self.tree.setStyleSheet("QTreeView::item { height: 22px; }")
        self.tree.setItemDelegate(
            _ExplorerItemDelegate(self.tree, self.proxy, self.model, self.tree)
        )
        self.tree.setAnimated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setAllColumnsShowFocus(False)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        for col in range(1, 4):
            self.tree.hideColumn(col)
        self.tree.doubleClicked.connect(self._on_double_clicked)
        self.tree.setExpandsOnDoubleClick(True)
        layout.addWidget(self.tree, 1)

        # ── Empty state (no project open) ─────────────────────────────
        self.empty_state = QFrame()
        self.empty_state.setObjectName("explorerEmpty")
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setContentsMargins(12, 16, 12, 16)
        empty_layout.setSpacing(8)
        empty_layout.addStretch(1)
        empty_title = QLabel("No project open")
        empty_title.setObjectName("explorerEmptyTitle")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_title)
        empty_hint = QLabel("Open a folder or create a new project to browse its files here.")
        empty_hint.setObjectName("explorerEmptyHint")
        empty_hint.setWordWrap(True)
        empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_hint)
        open_btn = QPushButton("Open Project…")
        open_btn.setObjectName("explorerEmptyButton")
        open_btn.setProperty("primary", True)
        open_btn.clicked.connect(self.project_open_requested.emit)
        empty_layout.addWidget(open_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        create_btn = QPushButton("New Project…")
        create_btn.setObjectName("explorerEmptyButton")
        create_btn.setProperty("secondary", True)
        create_btn.clicked.connect(self.project_create_requested.emit)
        empty_layout.addWidget(create_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch(2)
        layout.addWidget(self.empty_state, 1)
        self.empty_state.setVisible(False)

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

    # ── root / theme ──────────────────────────────────────────────────
    def set_root(self, path: str) -> None:
        self._root = path
        self.proxy.set_root(path)
        src_index = self.model.setRootPath(path)
        proxy_index = self.proxy.mapFromSource(src_index)
        self.tree.setRootIndex(proxy_index)
        has_project = bool(path)
        self.workspace_label.setText(Path(path).name if has_project else "No project open")
        self.tree.setVisible(has_project)
        self.empty_state.setVisible(not has_project)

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
        color = str(tokens.get("text_muted") or "#8b8e96")
        for btn, icon_name in getattr(self, "_themed_buttons", []):
            icon = ui_icon(icon_name, color)
            if not icon.isNull():
                btn.setIcon(icon)

    def reveal_path(self, path: str) -> None:
        """Expand and select a workspace path in the tree (e.g. active editor file)."""
        if not self._root or not path:
            return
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
        if obj is self._inline_editor and event.type() == event.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self._cancel_inline_editor()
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
            menu.addAction("Add to Agent Chat", lambda: self.file_context_requested.emit(path))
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
