"""Git source control panel: Kilo-style SCM (branch, commit, changes)."""
from __future__ import annotations

import re
from pathlib import Path

from aura.integrations.git import GitAdapter, GitStatusEntry, split_diff_hunks
from aura.ui.qt import (
    QApplication,
    QCheckBox,
    QColor,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QEvent,
    QFont,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QObject,
    QPlainTextEdit,
    QPushButton,
    QRunnable,
    QScrollArea,
    QSize,
    QSizePolicy,
    QSplitter,
    Qt,
    QThreadPool,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.chat_3d import SLAB_PAD, ChatSlab
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.diff_view import UnifiedDiffHighlighter
from aura.ui.widgets.file_icons import file_icon, ui_icon
from aura.ui.widgets.sidebar_3d import CompactRowDelegate

ROLE_INDEX = 256
ROLE_STAGED = 257


class _GitPanelSignals(QObject):
    done = Signal(int, object)


class _GitPanelRefreshWorker(QRunnable):
    """Collects status, branches and recent commits off the GUI thread."""

    def __init__(self, adapter: GitAdapter, generation: int) -> None:
        super().__init__()
        self._adapter = adapter
        self._generation = generation
        self.signals = _GitPanelSignals()

    def run(self) -> None:  # noqa: D102 (QRunnable API)
        payload: dict[str, object] = {"error": "", "status": None, "overview": None, "commits": []}
        try:
            payload["status"] = self._adapter.status()
        except Exception as exc:
            payload["error"] = str(exc)
        if payload["status"] is not None:
            try:
                payload["overview"] = self._adapter.branch_overview()
            except Exception:
                payload["overview"] = None
            try:
                payload["commits"] = self._adapter.log(20) if self._adapter.is_repo() else []
            except Exception:
                payload["commits"] = []
        self.signals.done.emit(self._generation, payload)


class _HunkStageDialog(QDialog):
    """Pick individual hunks from a unified diff to stage or unstage."""

    def __init__(self, path: str, diff_text: str, staged_side: bool, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("hunkDialog")
        self.setWindowTitle("Unstage hunks" if staged_side else "Stage hunks")
        self.setMinimumSize(520, 360)
        self._header, self._hunks = split_diff_hunks(diff_text)
        self._checks: list[QCheckBox] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        verb = "unstage" if staged_side else "stage"
        header_frame = QFrame(self)
        header_frame.setObjectName("hunkDialogHeader")
        header_layout = QVBoxLayout(header_frame)
        header_layout.setContentsMargins(0, 0, 0, 6)
        header_layout.setSpacing(2)
        title = QLabel(f"{'Unstage' if staged_side else 'Stage'} selected hunks", header_frame)
        title.setObjectName("dialogTitle")
        title.setWordWrap(True)
        header_layout.addWidget(title)
        count = len(self._hunks)
        subtitle = QLabel(
            f"{path} \u00b7 {count} hunk{'s' if count != 1 else ''} \u00b7 pick the changes to {verb}",
            header_frame,
        )
        subtitle.setObjectName("mutedLabel")
        subtitle.setWordWrap(True)
        header_layout.addWidget(subtitle)
        layout.addWidget(header_frame)

        if not self._hunks:
            layout.addWidget(QLabel("No hunks found in this diff."))
        else:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            body = QWidget()
            body_layout = QVBoxLayout(body)
            body_layout.setContentsMargins(0, 0, 0, 0)
            body_layout.setSpacing(6)
            for i, hunk in enumerate(self._hunks):
                lines = hunk.strip().splitlines()
                header_line = lines[0] if lines else f"Hunk {i + 1}"
                preview = "\n".join(lines[1:4])
                row = QFrame()
                row.setObjectName("hunkRow")
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(10, 8, 10, 8)
                row_layout.setSpacing(10)
                check = QCheckBox()
                check.setObjectName("hunkCheck")
                check.setAccessibleName(header_line)
                check.setToolTip(header_line)
                check.setChecked(True)
                row_layout.addWidget(check, 0, Qt.AlignmentFlag.AlignTop)
                text_col = QVBoxLayout()
                text_col.setSpacing(2)
                head_label = QLabel(header_line)
                head_label.setObjectName("hunkHeader")
                text_col.addWidget(head_label)
                if preview:
                    preview_label = QLabel(preview)
                    preview_label.setObjectName("hunkPreview")
                    preview_label.setTextFormat(Qt.TextFormat.PlainText)
                    preview_label.setWordWrap(True)
                    text_col.addWidget(preview_label)
                row_layout.addLayout(text_col, 1)
                self._checks.append(check)
                body_layout.addWidget(row)
            body_layout.addStretch(1)
            scroll.setWidget(body)
            from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

            self._hunk_shade = ScrollEdgeShade(scroll)
            layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            "Unstage Selected" if staged_side else "Stage Selected"
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        from aura.ui.widgets.living_chrome import attach_pointer_light

        self.pointer_light = attach_pointer_light(self)
        self.pointer_light.raise_()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        try:
            from aura.ui.theme.tokens import active_tokens

            self.pointer_light.set_tokens(active_tokens())
            self.pointer_light.follow_host()
            self.pointer_light.raise_()
        except Exception:
            pass

    def selected_indices(self) -> list[int]:
        return [i for i, check in enumerate(self._checks) if check.isChecked()]


class GitPanel(QWidget):
    """Source control view: stage, commit, branches, history, remote sync."""

    review_requested_signal = Signal(str)
    worktree_open_requested = Signal(str)
    open_diff_requested = Signal(str, bool)  # repo-relative path, staged
    file_open_requested = Signal(str)  # repo-relative path

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cwd = ""
        self._adapter: GitAdapter | None = None
        self._refresh_generation = 0
        self._tokens: dict = DEFAULT_TOKENS
        self._staged_paths: list[str] = []
        self._unstaged_paths: list[str] = []
        self._build_ui()
        self.apply_theme(self._tokens)

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        self._themed_icon_buttons: list[tuple[QToolButton, str]] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_branch_row())
        layout.addWidget(self._build_commit_row())
        layout.addWidget(self._build_branch_tools_row())

        self.status_label = QLabel("No git repository")
        self.status_label.setObjectName("gitStatusLine")
        self.status_label.setContentsMargins(8, 0, 8, 2)
        layout.addWidget(self.status_label)

        splitter = QSplitter(self)
        splitter.setOrientation(Qt.Orientation.Vertical)
        splitter.addWidget(self._build_status_tree())
        splitter.addWidget(self._build_history_section())
        splitter.setSizes([250, 100])
        layout.addWidget(splitter, 1)

        self.diff_view = QPlainTextEdit()
        self.diff_view.setObjectName("gitDiffView")
        self.diff_view.setReadOnly(True)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.diff_view.setFont(font)
        self.diff_view.setMinimumHeight(84)
        self.diff_view.setMaximumHeight(260)
        self._diff_highlighter = UnifiedDiffHighlighter(self.diff_view.document(), self._tokens)
        self.diff_empty = DepthEmptyState(
            "git",
            "No diff selected",
            "Select a changed file above.",
            tokens=self._tokens,
            parent=self,
            emblem_size=32,
        )
        self.diff_empty.setMaximumHeight(150)
        self.diff_view.setVisible(False)
        layout.addWidget(self.diff_empty)
        layout.addWidget(self.diff_view)

    def _icon_button(self, icon_name: str, tip: str, slot) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("explorerActionButton")
        btn.setToolTip(tip)
        btn.setAccessibleName(tip)
        btn.setAutoRaise(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        color = str(self._tokens.get("text_muted") or "#8b8e96")
        icon = ui_icon(icon_name, color)
        if icon.isNull():
            btn.setText(icon_name)
        else:
            btn.setIcon(icon)
            self._themed_icon_buttons.append((btn, icon_name))
        btn.clicked.connect(slot)
        return btn

    def _build_header(self) -> QWidget:
        # Kept for compatibility: the branch row is the panel header now.
        return self._build_branch_row()

    def _build_branch_row(self) -> QWidget:
        """Kilo SCM top row: ⎇ branch picker + sync actions."""
        row = QWidget()
        row.setObjectName("gitBranchRow")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(8, 4, 8, 2)
        row_layout.setSpacing(3)

        branch_glyph = QLabel()
        branch_glyph.setObjectName("gitBranchGlyph")
        self._branch_icon_label = branch_glyph
        branch_pixmap = ui_icon("git_branch", str(self._tokens.get("accent_soft") or "#8aabf9"), size=18).pixmap(18, 18)
        if not branch_pixmap.isNull():
            branch_glyph.setPixmap(branch_pixmap)
        else:
            branch_glyph.setText("⎇")
        row_layout.addWidget(branch_glyph)

        self.branch_combo = QComboBox()
        self.branch_combo.setObjectName("flatCombo")
        self.branch_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.branch_combo.setMinimumContentsLength(6)
        self.branch_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.branch_combo.setToolTip("Current branch — pick another, then Switch")
        row_layout.addWidget(self.branch_combo, 1)

        switch_btn = self._icon_button("switch_branch", "Switch to the selected branch", self._switch_branch)
        switch_btn.setObjectName("explorerActionButton")
        row_layout.addWidget(switch_btn)
        self.switch_btn = switch_btn

        self.fetch_btn = self._icon_button("download", "Fetch from remotes", self._fetch)
        self.pull_btn = self._icon_button("arrow_down", "Pull (fast-forward)", self._pull)
        self.push_btn = self._icon_button("arrow_up", "Push to remote", self._push)
        self.refresh_btn = self._icon_button("refresh", "Refresh git status", self.refresh)
        for btn in (self.fetch_btn, self.pull_btn, self.push_btn, self.refresh_btn):
            row_layout.addWidget(btn)
        return row

    def _build_commit_row(self) -> QWidget:
        """VS Code-style commit box: message field above a slim action row."""
        box = ChatSlab(kind="card")
        box.setObjectName("gitCommitBox")
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(
            8 + int(SLAB_PAD), 4 + int(SLAB_PAD), 8 + int(SLAB_PAD), 5 + int(SLAB_PAD)
        )
        box_layout.setSpacing(5)

        self.commit_input = QLineEdit()
        self.commit_input.setObjectName("gitCommitInput")
        self.commit_input.setPlaceholderText("Message (Enter commits staged files)")
        self.commit_input.setClearButtonEnabled(True)
        self.commit_input.returnPressed.connect(self._commit)
        box_layout.addWidget(self.commit_input)

        actions = QGridLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(4)
        action_widgets: list[QPushButton] = []

        def action_button(label: str, tip: str, slot, *, primary: bool = False) -> QPushButton:
            btn = QPushButton(label)
            btn.setObjectName("compactButton")
            if primary:
                btn.setProperty("primary", True)
            else:
                btn.setProperty("secondary", True)
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(slot)
            action_widgets.append(btn)
            return btn

        action_button(
            "Stage",
            "Stage every change",
            lambda: self._run_git(self._adapter.stage_all if self._adapter else None),
        )
        action_button(
            "Unstage",
            "Unstage every staged file",
            lambda: self._run_git(self._adapter.unstage_all if self._adapter else None),
        )
        action_button(
            "Stash",
            "Stash working-tree changes (uses the message above if set)",
            self._stash,
        )
        action_button("Pop", "Pop the latest stash", self._stash_pop)
        action_button(
            "Review",
            "Send the working-tree diff to the agent for review",
            self._request_review,
        )
        for index, widget in enumerate(action_widgets):
            actions.addWidget(widget, index // 3, index % 3)
        box_layout.addLayout(actions)

        self.commit_btn = QPushButton("Commit")
        commit_icon = ui_icon("check", str(self._tokens.get("accent") or "#6c94f5"), size=13)
        if not commit_icon.isNull():
            self.commit_btn.setIcon(commit_icon)
            self.commit_btn.setIconSize(QSize(13, 13))
        self.commit_btn.setObjectName("gitCommitButton")
        self.commit_btn.setProperty("primary", True)
        self.commit_btn.setToolTip("Commit staged files with this message")
        self.commit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.commit_btn.clicked.connect(lambda: self._commit())
        commit_row = QHBoxLayout()
        commit_row.setContentsMargins(0, 0, 0, 0)
        commit_row.setSpacing(4)
        commit_row.addWidget(self.commit_btn, 1)
        self.commit_menu_btn = QToolButton()
        self.commit_menu_btn.setObjectName("gitCommitMenuButton")
        self.commit_menu_btn.setText("\u25be")
        self.commit_menu_btn.setToolTip("More commit actions")
        self.commit_menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.commit_menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        commit_menu = QMenu(self.commit_menu_btn)
        commit_menu.addAction("Commit (Amend)", lambda: self._commit(amend=True))
        commit_menu.addSeparator()
        commit_menu.addAction("Commit & Push", lambda: self._commit(push=True))
        commit_menu.addAction("Commit & Sync", lambda: self._commit(push=True, sync=True))
        self.commit_menu_btn.setMenu(commit_menu)
        commit_row.addWidget(self.commit_menu_btn)
        box_layout.addLayout(commit_row)
        return box

    def _build_branch_tools_row(self) -> QWidget:
        """New-branch / worktree creation, kept to one slim muted row."""
        row = QWidget()
        row.setObjectName("gitBranchToolsRow")
        row_layout = QVBoxLayout(row)
        row_layout.setContentsMargins(8, 0, 8, 4)
        row_layout.setSpacing(4)
        self.new_branch_input = QLineEdit()
        self.new_branch_input.setObjectName("gitNewBranchInput")
        self.new_branch_input.setPlaceholderText("New branch / worktree name…")
        self.new_branch_input.returnPressed.connect(self._create_branch)
        row_layout.addWidget(self.new_branch_input)
        branch_buttons = QHBoxLayout()
        branch_buttons.setContentsMargins(0, 0, 0, 0)
        branch_buttons.setSpacing(4)
        create_btn = QPushButton("Create")
        create_btn.setObjectName("compactButton")
        create_btn.setProperty("secondary", True)
        create_btn.setToolTip("Create and switch to this branch")
        create_btn.clicked.connect(self._create_branch)
        branch_buttons.addWidget(create_btn)
        worktree_btn = QPushButton("Worktree")
        worktree_btn.setObjectName("compactButton")
        worktree_btn.setProperty("secondary", True)
        worktree_btn.setToolTip("Create .worktrees/<name> on a new branch named above and open it as workspace")
        worktree_btn.clicked.connect(self._create_worktree)
        branch_buttons.addWidget(worktree_btn)
        branch_buttons.addStretch(1)
        row_layout.addLayout(branch_buttons)
        return row

    def _build_status_tree(self) -> QWidget:
        self.tree = QTreeWidget()
        self.tree.setObjectName("flatTree")
        self.tree.setMouseTracking(True)
        self.tree.setItemDelegate(CompactRowDelegate(self.tree))
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._tree_shade = ScrollEdgeShade(self.tree)
        self.tree.setHeaderHidden(True)
        # Column 0: file name (+ icon); column 1: right-aligned status letter.
        self.tree.setColumnCount(2)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setIndentation(12)
        self.tree.setUniformRowHeights(True)
        self.tree.itemClicked.connect(self._show_diff)
        self.tree.itemDoubleClicked.connect(self._open_diff_in_editor)
        self.tree.itemActivated.connect(self._open_diff_in_editor)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        self.empty_state = DepthEmptyState(
            "git_branch",
            "No folder open",
            "Open a folder to stage, commit and review changes.",
            tokens=self._tokens,
            parent=self.tree.viewport(),
        )
        self.tree.viewport().installEventFilter(self)
        self._position_git_empty()
        self.empty_state.show()
        return self.tree

    def _show_git_empty(self, title: str, subtitle: str, icon_name: str = "git_branch") -> None:
        self.empty_state.set_content(title, subtitle, icon_name)
        self._position_git_empty()
        self.empty_state.show()
        self.empty_state.raise_()

    def _hide_git_empty(self) -> None:
        self.empty_state.hide()

    def _position_git_empty(self) -> None:
        viewport = self.tree.viewport()
        width = max(200, min(340, viewport.width() - 24))
        height = min(180, max(136, viewport.height() - 16))
        x = (viewport.width() - width) // 2
        y = max(4, (viewport.height() - height) // 2 - 10)
        self.empty_state.setGeometry(x, y, width, height)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        tree = getattr(self, "tree", None)
        if (
            tree is not None
            and obj is tree.viewport()
            and event.type() == QEvent.Type.Resize
            and hasattr(self, "empty_state")
        ):
            self._position_git_empty()
        return super().eventFilter(obj, event)

    def _build_history_section(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toggle_row = QWidget()
        toggle_row.setObjectName("gitHistoryHeader")
        toggle_layout = QHBoxLayout(toggle_row)
        toggle_layout.setContentsMargins(8, 1, 8, 1)
        toggle_layout.setSpacing(4)
        self.history_toggle = QToolButton()
        self.history_toggle.setObjectName("explorerSectionHeader")
        self.history_toggle.setText("HISTORY")
        self.history_toggle.setCheckable(True)
        self.history_toggle.setChecked(True)
        self.history_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.history_toggle.setArrowType(Qt.ArrowType.DownArrow)
        self.history_toggle.clicked.connect(self._toggle_history)
        toggle_layout.addWidget(self.history_toggle)
        toggle_layout.addStretch()
        layout.addWidget(toggle_row)

        self.history_tree = QTreeWidget()
        self.history_tree.setObjectName("flatTree")
        self.history_tree.setMouseTracking(True)
        self.history_tree.setItemDelegate(CompactRowDelegate(self.history_tree))
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._history_shade = ScrollEdgeShade(self.history_tree)
        self.history_tree.setHeaderHidden(True)
        self.history_tree.setColumnCount(2)
        self.history_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.history_tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.history_tree.itemClicked.connect(self._show_commit_diff)
        self.history_tree.itemActivated.connect(self._show_commit_diff)
        layout.addWidget(self.history_tree, 1)
        return container

    # ------------------------------------------------------------- theming

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.diff_view.setStyleSheet(
            f"QPlainTextEdit {{ background:{tokens['editor_bg']}; color:{tokens['text']}; "
            f"border:1px solid {tokens['border_subtle'] if 'border_subtle' in tokens else tokens['border']}; "
            f"border-radius:6px; padding:6px; }}"
        )
        if hasattr(self, "_diff_highlighter"):
            self._diff_highlighter.set_tokens(tokens)
        diff_empty = getattr(self, "diff_empty", None)
        if diff_empty is not None:
            diff_empty.set_tokens(tokens)
        color = str(tokens.get("text_muted") or "#8b8e96")
        for btn, icon_name in getattr(self, "_themed_icon_buttons", []):
            icon = ui_icon(icon_name, color)
            if not icon.isNull():
                btn.setIcon(icon)
        branch_label = getattr(self, "_branch_icon_label", None)
        if branch_label is not None:
            accent = str(tokens.get("accent_soft") or tokens.get("accent") or "#f14e32")
            pixmap = ui_icon("git_branch", accent, size=18).pixmap(18, 18)
            if not pixmap.isNull():
                branch_label.setPixmap(pixmap)
        # Hidden panels refresh lazily when shown; avoid spawning git processes
        # on every theme apply at startup.
        if self.isVisible():
            self.refresh_async()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._adapter is not None:
            self.refresh_async()

    # ------------------------------------------------------------- helpers

    def _set_status_style(self, text: str, object_name: str, state: str = "") -> None:
        self.status_label.setText(text)
        self.status_label.setObjectName(object_name)
        if state:
            self.status_label.setProperty("state", state)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def _run_git(self, op) -> None:
        """Run a no-arg git operation, surface errors in the status line."""
        if op is None:
            return
        try:
            op()
        except Exception as exc:
            self._set_status_style(f"Git error: {exc}", "chip", "fail")
        self.refresh()

    def set_cwd(self, path: str) -> None:
        self._cwd = path
        self._adapter = GitAdapter(path) if path else None
        self.refresh_async()

    # ----------------------------------------------------------- git ops

    def _fetch(self) -> None:
        self._run_git(self._adapter.fetch if self._adapter else None)

    def _pull(self) -> None:
        self._run_git(self._adapter.pull if self._adapter else None)

    def _push(self) -> None:
        self._run_git(self._adapter.push if self._adapter else None)

    def _stash(self) -> None:
        if not self._adapter:
            return
        message = self.commit_input.text().strip() or "KALI IDE stash"
        try:
            self._adapter.stash_push(message)
        except Exception as exc:
            self._set_status_style(f"Stash failed: {exc}", "chip", "fail")
            return
        self.commit_input.clear()
        self._set_status_style("Stashed working changes", "branchBadge")
        self.refresh()

    def _stash_pop(self) -> None:
        if not self._adapter:
            return
        try:
            stashes = self._adapter.stash_list()
        except Exception as exc:
            self._set_status_style(f"Pop failed: {exc}", "chip", "fail")
            return
        if not stashes:
            self._set_status_style("No stashes to pop", "mutedLabel")
            return
        index = None
        if len(stashes) > 1:
            choice, ok = QInputDialog.getItem(self, "Pop Stash", "Stash:", stashes, 0, False)
            if not ok:
                return
            match = re.match(r"stash@\{(\d+)\}", choice)
            if match:
                index = int(match.group(1))
        try:
            self._adapter.stash_pop(index)
        except Exception as exc:
            self._set_status_style(f"Pop failed: {exc}", "chip", "fail")
            return
        self._set_status_style("Popped stash", "branchBadge")
        self.refresh()

    def _commit(self, amend: bool = False, push: bool = False, sync: bool = False) -> None:
        if not self._adapter:
            return
        message = self.commit_input.text().strip()
        if not message:
            self._set_status_style("Enter a commit message", "mutedLabel")
            return
        try:
            short = self._adapter.commit(message, amend=amend)
        except Exception as exc:
            self._set_status_style(f"Commit failed: {exc}", "chip", "fail")
            return
        self.commit_input.clear()
        label = f"Amended {short}" if amend else f"Committed {short}"
        if push or sync:
            try:
                if sync:
                    self._adapter.pull()
                self._adapter.push()
                label += " & synced" if sync else " & pushed"
            except Exception as exc:
                self._set_status_style(f"{label}, push failed: {exc}", "chip", "fail")
                self.refresh()
                return
        self._set_status_style(label, "branchBadge")
        self.refresh()

    def _switch_branch(self) -> None:
        name = self.branch_combo.currentText().strip()
        if name:
            self._run_git(lambda: self._adapter.switch_branch(name))

    def _create_branch(self) -> None:
        name = self.new_branch_input.text().strip()
        if not name:
            return
        self.new_branch_input.clear()
        self._run_git(lambda: self._adapter.create_branch(name))
        self._run_git(lambda: self._adapter.switch_branch(name))

    def _create_worktree(self) -> None:
        """Create an isolated per-task worktree and open it as the workspace."""
        if not self._adapter or not self._cwd:
            self._set_status_style("Open a workspace first", "mutedLabel")
            return
        name = self.new_branch_input.text().strip()
        if not name:
            self._set_status_style("Enter a task/branch name, then click Worktree", "mutedLabel")
            self.new_branch_input.setFocus()
            return
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-") or "task"
        root = Path(self._cwd)
        target = root / ".worktrees" / slug
        try:
            self._adapter.add_worktree(target, branch=name)
        except Exception as exc:
            self._set_status_style(f"Worktree failed: {exc}", "chip", "fail")
            return
        self._ensure_worktree_ignored(root)
        self.new_branch_input.clear()
        self._set_status_style(f"Worktree ready: .worktrees/{slug}", "branchBadge")
        self.refresh()
        self.worktree_open_requested.emit(str(target))

    def _ensure_worktree_ignored(self, root: Path) -> None:
        ignore = root / ".gitignore"
        try:
            text = ignore.read_text(encoding="utf-8", errors="replace") if ignore.is_file() else ""
            if ".worktrees/" not in text.splitlines():
                with ignore.open("a", encoding="utf-8") as handle:
                    if text and not text.endswith("\n"):
                        handle.write("\n")
                    handle.write(".worktrees/\n")
        except OSError:
            pass

    def _toggle_history(self) -> None:
        checked = self.history_toggle.isChecked()
        self.history_tree.setVisible(checked)
        self.history_toggle.setArrowType(
            Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow
        )

    def _request_review(self) -> None:
        if not self._adapter or not self._adapter.is_repo():
            self._set_status_style("No git repository", "mutedLabel")
            return
        try:
            diff = self._adapter.diff()
        except Exception as exc:
            self._set_status_style(f"Git diff failed: {exc}", "chip", "fail")
            return
        if not diff.strip():
            self._set_status_style("Working tree has no unstaged diff", "mutedLabel")
            return
        self.review_requested_signal.emit(diff[:24000])

    # -------------------------------------------------------- tree views

    def _reset_view(self) -> None:
        self.tree.clear()
        self._staged_paths = []
        self._unstaged_paths = []

    def refresh(self) -> None:
        self._refresh_generation += 1
        self._reset_view()
        if not self._adapter:
            self._show_no_repo()
            return
        try:
            status = self._adapter.status()
        except Exception as exc:
            self._show_git_error(exc)
            return
        if status.branch == "(not a git repository)":
            self._show_not_a_repo()
            return
        try:
            overview = self._adapter.branch_overview()
        except Exception:
            overview = None
        try:
            commits = self._adapter.log(20) if self._adapter.is_repo() else []
        except Exception:
            commits = []
        self._populate(status, overview, commits)

    def refresh_async(self) -> None:
        """Refresh off the GUI thread so opening the panel never blocks on git."""
        self._refresh_generation += 1
        generation = self._refresh_generation
        self._reset_view()
        adapter = self._adapter
        if adapter is None:
            self._show_no_repo()
            return
        worker = _GitPanelRefreshWorker(adapter, generation)
        worker.signals.done.connect(self._on_refresh_worker_done)
        QThreadPool.globalInstance().start(worker)

    def _on_refresh_worker_done(self, generation: int, payload: object) -> None:
        if generation != self._refresh_generation:
            return
        data = payload if isinstance(payload, dict) else {}
        if data.get("error"):
            self._set_status_style(f"Git error: {data['error']}", "chip", "fail")
            self._show_git_empty("Git unavailable", str(data["error"]), "git_branch")
            return
        status = data.get("status")
        if status is None:
            return
        if status.branch == "(not a git repository)":
            self._show_not_a_repo()
            return
        self._populate(status, data.get("overview"), list(data.get("commits") or []))

    def _show_no_repo(self) -> None:
        self.branch_combo.clear()
        self.history_tree.clear()
        self._set_status_style("No git repository", "mutedLabel")
        self._show_git_empty(
            "No folder open",
            "Open a folder to stage, commit and review changes.",
        )

    def _show_not_a_repo(self) -> None:
        self.branch_combo.clear()
        self.history_tree.clear()
        self._set_status_style("No git repository", "mutedLabel")
        self._show_git_empty(
            "No Git repository",
            "Initialize Git in this folder to start tracking changes.",
        )

    def _show_git_error(self, exc: Exception) -> None:
        self._set_status_style(f"Git error: {exc}", "chip", "fail")
        self._show_git_empty("Git unavailable", str(exc), "git_branch")

    def _populate(self, status, overview, commits) -> None:
        self._apply_branches(overview)
        self._apply_history(commits)
        branch_text = status.branch
        if status.ahead:
            branch_text += f" ↑{status.ahead}"
        if status.behind:
            branch_text += f" ↓{status.behind}"
        self._set_status_style(f"⎇ {branch_text}", "branchBadge")

        if not status.entries:
            item = QTreeWidgetItem(["Working tree clean", ""])
            item.setForeground(0, QColor(self._tokens.get("text_faint", "#888888")))
            self.tree.addTopLevelItem(item)
            self._show_git_empty(
                "Working tree clean",
                "Your changes will appear here when files are modified.",
                "check",
            )
            return

        staged_items = []
        unstaged_items = []
        for e in status.entries:
            item = self._status_item(e, staged=True)
            if e.index_status not in (" ", "?"):
                staged_items.append(item)
                self._staged_paths.append(e.path)
            if e.worktree_status != " " or e.index_status == "?":
                unstaged_items.append(self._status_item(e, staged=False))
                self._unstaged_paths.append(e.path)
        if staged_items:
            root = self._group_item(f"STAGED CHANGES ({len(staged_items)})")
            for child in staged_items:
                root.addChild(child)
            self.tree.addTopLevelItem(root)
            root.setExpanded(True)
        if unstaged_items:
            root = self._group_item(f"CHANGES ({len(unstaged_items)})")
            for child in unstaged_items:
                root.addChild(child)
            self.tree.addTopLevelItem(root)
            root.setExpanded(True)
        self._hide_git_empty()

    def _group_item(self, label: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem([label, ""])
        font = QFont()
        font.setBold(True)
        font.setPointSize(8)
        item.setFont(0, font)
        item.setForeground(0, QColor(self._tokens.get("text_faint", "#888888")))
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        return item

    def _status_letter(self, e: GitStatusEntry) -> str:
        if e.worktree_status not in (" ", ""):
            return e.worktree_status
        return e.index_status if e.index_status not in (" ", "") else "?"

    def _status_color(self, letter: str) -> str:
        tokens = self._tokens
        return {
            "M": tokens.get("warning", "#f0b23e"),
            "A": tokens.get("success", "#2fbf71"),
            "D": tokens.get("error", "#ef6464"),
            "R": tokens.get("accent_soft", "#7d94ff"),
            "C": tokens.get("accent_soft", "#7d94ff"),
            "U": tokens.get("warning", "#f0b23e"),
            "!": tokens.get("error", "#ef6464"),
            "?": tokens.get("text_faint", "#888888"),
        }.get(letter, tokens.get("text_muted", "#999999"))

    def _status_item(self, e: GitStatusEntry, *, staged: bool | None = None) -> QTreeWidgetItem:
        name = Path(e.path).name or e.path
        if staged is True:
            letter = e.index_status if e.index_status not in (" ", "") else "?"
        elif staged is False:
            letter = e.worktree_status if e.worktree_status not in (" ", "") else "?"
        else:
            letter = self._status_letter(e)
        if e.is_conflict:
            letter = "!"
        item = QTreeWidgetItem([name, letter])
        item.setData(0, ROLE_INDEX, e.path)
        item.setData(
            0, ROLE_STAGED, (e.index_status not in (" ", "?")) if staged is None else staged
        )
        item.setToolTip(0, f"{e.path}\n{self._label_for(e)}")
        item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        item.setForeground(1, QColor(self._status_color(letter)))
        try:
            icon_path = str(Path(self._cwd) / e.path) if self._cwd else e.path
            icon = file_icon(icon_path)
            if not icon.isNull():
                item.setIcon(0, icon)
        except Exception:
            pass
        return item

    def _apply_branches(self, overview) -> None:
        self.branch_combo.clear()
        if not overview:
            return
        for name in overview["local"]:
            self.branch_combo.addItem(name)
        if overview["remote"]:
            for name in overview["remote"]:
                self.branch_combo.addItem(name)
        index = self.branch_combo.findText(overview["current"])
        if index >= 0:
            self.branch_combo.setCurrentIndex(index)

    def _apply_history(self, commits) -> None:
        self.history_tree.clear()
        for c in commits:
            item = QTreeWidgetItem([c["subject"] or c["hash"][:7], c["hash"][:7]])
            commit_icon = ui_icon("commit", str(self._tokens.get("text_faint") or "#888888"), size=16)
            if not commit_icon.isNull():
                item.setIcon(0, commit_icon)
            item.setData(0, ROLE_INDEX, c["hash"])
            item.setToolTip(0, f"{c['hash']}\n{c['author']} · {c['date']}\n{c['subject']}")
            item.setForeground(1, QColor(self._tokens.get("text_faint", "#888888")))
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.history_tree.addTopLevelItem(item)

    def _label_for(self, e: GitStatusEntry) -> str:
        code_map = {
            "M": "modified",
            "A": "added",
            "D": "deleted",
            "R": "renamed",
            "C": "copied",
            "U": "updated",
            "?": "untracked",
        }
        idx = code_map.get(e.index_status, e.index_status)
        wt = code_map.get(e.worktree_status, e.worktree_status)
        if e.index_status != " " and e.worktree_status != " ":
            return f"{e.path}  ({idx})" if idx == wt else f"{e.path}  ({idx}, {wt})"
        if e.index_status != " ":
            return f"{e.path}  ({idx})"
        return f"{e.path}  ({wt})"

    def diff_text(self, path: str, staged: bool) -> str:
        """Unified diff for a repo-relative path (staged or worktree side)."""
        if not self._adapter or not self._adapter.is_repo():
            return ""
        try:
            return self._adapter.diff(path, staged=staged)
        except Exception as exc:
            return f"Error loading diff: {exc}"

    def _show_diff(self, item: QTreeWidgetItem, _column: int) -> None:
        path = item.data(0, ROLE_INDEX)
        staged = bool(item.data(0, ROLE_STAGED))
        if not path:
            return
        self._set_diff_text(self.diff_text(path, staged))

    def _open_diff_in_editor(self, item: QTreeWidgetItem, _column: int) -> None:
        path = item.data(0, ROLE_INDEX)
        staged = bool(item.data(0, ROLE_STAGED))
        if not path or path not in self._staged_paths + self._unstaged_paths:
            return
        self.open_diff_requested.emit(path, staged)

    def _show_commit_diff(self, item: QTreeWidgetItem, _column: int) -> None:
        commit_hash = item.data(0, ROLE_INDEX)
        if not commit_hash or not self._adapter:
            return
        try:
            proc = self._adapter._run(["show", "--no-color", "--no-ext-diff", commit_hash])
            diff_text = proc.stdout
        except Exception as exc:
            diff_text = f"Error loading commit: {exc}"
        self._set_diff_text(diff_text)

    def _set_diff_text(self, text: str) -> None:
        has_diff = bool(str(text or "").strip())
        if has_diff:
            self.diff_view.setPlainText(text)
        else:
            self.diff_view.clear()
        self.diff_view.setVisible(has_diff)
        self.diff_empty.setVisible(not has_diff)

    def _show_context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None or not self._adapter or not self._adapter.is_repo():
            return
        path = item.data(0, ROLE_INDEX)
        if path is None or path not in self._staged_paths + self._unstaged_paths:
            return
        staged = bool(item.data(0, ROLE_STAGED))
        menu = QMenu(self)
        if staged:
            menu.addAction("Unstage", lambda: self._run_git(lambda: self._adapter.unstage([path])))
        else:
            menu.addAction("Stage", lambda: self._run_git(lambda: self._adapter.stage([path])))
        menu.addSeparator()
        menu.addAction("Open File", lambda: self.file_open_requested.emit(str(path)))
        menu.addAction(
            "Copy Path",
            lambda p=str(path): QApplication.clipboard().setText(str(Path(self._cwd or "") / p)),
        )
        menu.addAction("View diff", lambda: self._show_diff(item, 0))
        menu.addAction("Open Diff in Editor", lambda: self._open_diff_in_editor(item, 0))
        menu.addSeparator()
        if staged:
            menu.addAction("Unstage Hunks…", lambda: self._stage_hunks(path, staged=True))
        else:
            menu.addAction("Stage Hunks…", lambda: self._stage_hunks(path, staged=False))
        menu.addSeparator()
        menu.addAction("Discard Changes…", lambda: self._discard_changes(path))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _discard_changes(self, path: str) -> None:
        if not self._adapter or not self._adapter.is_repo():
            return
        result = QMessageBox.question(
            self,
            "Discard Changes",
            f"Discard all changes in {Path(path).name}? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result != QMessageBox.StandardButton.Yes:
            return
        try:
            self._adapter.discard_changes(path)
        except Exception as exc:
            self._set_status_style(f"Discard failed: {exc}", "chip", "fail")
            return
        self._set_status_style(f"Discarded changes in {Path(path).name}", "branchBadge")
        self.refresh()

    def _stage_hunks(self, path: str, *, staged: bool) -> None:
        """Stage or unstage selected hunks of one file via ``git apply --cached``."""
        if not self._adapter or not self._adapter.is_repo():
            return
        diff_text = self.diff_text(path, staged)
        if not diff_text.strip():
            self._set_status_style("No diff for that file", "mutedLabel")
            return
        dialog = _HunkStageDialog(path, diff_text, staged_side=staged, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = dialog.selected_indices()
        if not selected:
            self._set_status_style("No hunks selected", "mutedLabel")
            return
        header, hunks = split_diff_hunks(diff_text)
        patch = header + "".join(hunks[i] for i in selected)
        try:
            self._adapter.apply_index_patch(patch, reverse=staged)
        except Exception as exc:
            self._set_status_style(f"Hunk apply failed: {exc}", "chip", "fail")
            return
        verb = "unstaged" if staged else "staged"
        self._set_status_style(f"{verb.capitalize()} {len(selected)} hunk(s) in {Path(path).name}", "branchBadge")
        self.refresh()
