"""Git source control panel: staging, commit, branches, history, remotes."""
from __future__ import annotations

from aura.integrations.git import GitAdapter, GitStatusEntry
from aura.ui.qt import (
    QColor,
    QComboBox,
    QFont,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QSyntaxHighlighter,
    Qt,
    QTextCharFormat,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.primitives import SectionHeader

ROLE_INDEX = 256
ROLE_STAGED = 257


class _DiffHighlighter(QSyntaxHighlighter):
    """Colors unified diff headers, hunk markers, additions, and deletions."""

    def __init__(self, document, tokens: dict) -> None:
        super().__init__(document)
        self._tokens = tokens

    def set_tokens(self, tokens: dict) -> None:
        self._tokens = tokens
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        if not text:
            return
        fmt = QTextCharFormat()
        if text.startswith(("diff --git", "index ", "--- ", "+++ ")):
            fmt.setForeground(QColor(self._tokens["text_muted"]))
            fmt.setFontWeight(QFont.Weight.Bold)
            self.setFormat(0, len(text), fmt)
        elif text.startswith("@@"):
            fmt.setForeground(QColor(self._tokens["accent_soft"]))
            fmt.setFontWeight(QFont.Weight.Bold)
            bg = QColor(self._tokens["accent"])
            bg.setAlpha(28)
            fmt.setBackground(bg)
            self.setFormat(0, len(text), fmt)
        elif text.startswith("+"):
            fmt.setForeground(QColor(self._tokens["success"]))
            bg = QColor(self._tokens["success"])
            bg.setAlpha(24)
            fmt.setBackground(bg)
            self.setFormat(0, len(text), fmt)
        elif text.startswith("-"):
            fmt.setForeground(QColor(self._tokens["error"]))
            bg = QColor(self._tokens["error"])
            bg.setAlpha(24)
            fmt.setBackground(bg)
            self.setFormat(0, len(text), fmt)


class GitPanel(QWidget):
    """Source control view: stage, commit, branches, history, remote sync."""

    review_requested_signal = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cwd = ""
        self._adapter: GitAdapter | None = None
        self._tokens: dict = DEFAULT_TOKENS
        self._staged_paths: list[str] = []
        self._unstaged_paths: list[str] = []
        self._build_ui()
        self.apply_theme(self._tokens)

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_header())
        layout.addWidget(self._build_commit_row())
        layout.addWidget(self._build_branch_row())

        splitter = QSplitter(self)
        splitter.setOrientation(Qt.Orientation.Vertical)
        splitter.addWidget(self._build_status_tree())
        splitter.addWidget(self._build_history_section())
        splitter.setSizes([260, 140])
        layout.addWidget(splitter, 1)

        self.diff_view = QPlainTextEdit()
        self.diff_view.setReadOnly(True)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.diff_view.setFont(font)
        self.diff_view.setPlaceholderText("Select a changed file to view its diff.")
        self._diff_highlighter = _DiffHighlighter(self.diff_view.document(), self._tokens)
        layout.addWidget(self.diff_view, 1)

    def _build_header(self) -> QWidget:
        header_bar = QWidget()
        header_bar.setObjectName("panelToolbar")
        header = QHBoxLayout(header_bar)
        header.setContentsMargins(12, 8, 12, 8)
        header.setSpacing(6)
        header.addWidget(SectionHeader("Source Control"))
        self.status_label = QLabel("No git repository")
        self.status_label.setObjectName("mutedLabel")
        header.addWidget(self.status_label)
        header.addStretch()
        self.fetch_btn = self._tool_button("Fetch", self._fetch)
        self.pull_btn = self._tool_button("Pull", self._pull)
        self.push_btn = self._tool_button("Push", self._push)
        self.review_btn = self._tool_button("Review with AI", self._request_review)
        for btn in (self.fetch_btn, self.pull_btn, self.push_btn, self.review_btn):
            header.addWidget(btn)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("compactButton")
        refresh_btn.setProperty("secondary", True)
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(refresh_btn)
        return header_bar

    def _build_commit_row(self) -> QWidget:
        row = QWidget()
        row.setObjectName("panelToolbar")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(12, 0, 12, 8)
        row_layout.setSpacing(6)
        self.commit_input = QLineEdit()
        self.commit_input.setPlaceholderText("Commit message (staged files only)")
        self.commit_input.returnPressed.connect(self._commit)
        row_layout.addWidget(self.commit_input, 1)
        self.commit_btn = QPushButton("Commit Staged")
        self.commit_btn.setObjectName("compactButton")
        self.commit_btn.setProperty("primary", True)
        self.commit_btn.clicked.connect(self._commit)
        row_layout.addWidget(self.commit_btn)
        stage_all_btn = QPushButton("Stage All")
        stage_all_btn.setObjectName("compactButton")
        stage_all_btn.setProperty("secondary", True)
        stage_all_btn.clicked.connect(lambda: self._run_git(self._adapter.stage_all if self._adapter else None))
        row_layout.addWidget(stage_all_btn)
        unstage_all_btn = QPushButton("Unstage All")
        unstage_all_btn.setObjectName("compactButton")
        unstage_all_btn.setProperty("secondary", True)
        unstage_all_btn.clicked.connect(lambda: self._run_git(self._adapter.unstage_all if self._adapter else None))
        row_layout.addWidget(unstage_all_btn)
        return row

    def _build_branch_row(self) -> QWidget:
        row = QWidget()
        row.setObjectName("panelToolbar")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(12, 0, 12, 8)
        row_layout.setSpacing(6)
        label = QLabel("Branch:")
        label.setObjectName("mutedLabel")
        row_layout.addWidget(label)
        self.branch_combo = QComboBox()
        self.branch_combo.setObjectName("flatCombo")
        row_layout.addWidget(self.branch_combo, 1)
        switch_btn = QPushButton("Switch")
        switch_btn.setObjectName("compactButton")
        switch_btn.setProperty("secondary", True)
        switch_btn.clicked.connect(self._switch_branch)
        row_layout.addWidget(switch_btn)
        self.new_branch_input = QLineEdit()
        self.new_branch_input.setPlaceholderText("New branch name")
        row_layout.addWidget(self.new_branch_input, 1)
        create_btn = QPushButton("Create")
        create_btn.setObjectName("compactButton")
        create_btn.setProperty("secondary", True)
        create_btn.clicked.connect(self._create_branch)
        row_layout.addWidget(create_btn)
        return row

    def _build_status_tree(self) -> QWidget:
        self.tree = QTreeWidget()
        self.tree.setObjectName("flatTree")
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)
        self.tree.itemClicked.connect(self._show_diff)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        return self.tree

    def _build_history_section(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toggle_row = QWidget()
        toggle_layout = QHBoxLayout(toggle_row)
        toggle_layout.setContentsMargins(12, 4, 12, 4)
        toggle_layout.setSpacing(6)
        self.history_toggle = QToolButton()
        self.history_toggle.setObjectName("ghostButton")
        self.history_toggle.setText("History")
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
        self.history_tree.setHeaderHidden(True)
        self.history_tree.setColumnCount(1)
        self.history_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.history_tree.itemClicked.connect(self._show_commit_diff)
        layout.addWidget(self.history_tree, 1)
        return container

    def _tool_button(self, label: str, slot) -> QPushButton:
        btn = QPushButton(label)
        btn.setObjectName("compactButton")
        btn.setProperty("secondary", True)
        btn.clicked.connect(slot)
        return btn

    # ------------------------------------------------------------- theming

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.diff_view.setStyleSheet(
            f"QPlainTextEdit {{ background:{tokens['editor_bg']}; color:{tokens['text']}; "
            f"border:1px solid {tokens['border']}; border-radius:8px; padding:10px; }}"
        )
        if hasattr(self, "_diff_highlighter"):
            self._diff_highlighter.set_tokens(tokens)
        self.refresh()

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
        self.refresh()

    # ----------------------------------------------------------- git ops

    def _fetch(self) -> None:
        self._run_git(self._adapter.fetch if self._adapter else None)

    def _pull(self) -> None:
        self._run_git(self._adapter.pull if self._adapter else None)

    def _push(self) -> None:
        self._run_git(self._adapter.push if self._adapter else None)

    def _commit(self) -> None:
        if not self._adapter:
            return
        message = self.commit_input.text().strip()
        if not message:
            self._set_status_style("Enter a commit message", "mutedLabel")
            return
        try:
            short = self._adapter.commit(message)
        except Exception as exc:
            self._set_status_style(f"Commit failed: {exc}", "chip", "fail")
            return
        self.commit_input.clear()
        self._set_status_style(f"Committed {short}", "branchBadge")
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

    def refresh(self) -> None:
        self.tree.clear()
        self._staged_paths = []
        self._unstaged_paths = []
        self._refresh_branches()
        self._refresh_history()
        if not self._adapter or not self._adapter.is_repo():
            self._set_status_style("No git repository", "mutedLabel")
            return
        try:
            status = self._adapter.status()
        except Exception as exc:
            self._set_status_style(f"Git error: {exc}", "chip", "fail")
            return
        branch_text = status.branch
        if status.ahead:
            branch_text += f" ↑{status.ahead}"
        if status.behind:
            branch_text += f" ↓{status.behind}"
        self._set_status_style(f"⎇ {branch_text}", "branchBadge")

        if not status.entries:
            item = QTreeWidgetItem(["Working tree clean"])
            self.tree.addTopLevelItem(item)
            return

        staged_items = []
        unstaged_items = []
        for e in status.entries:
            label = self._label_for(e)
            item = QTreeWidgetItem([label])
            item.setData(0, ROLE_INDEX, e.path)
            item.setData(0, ROLE_STAGED, e.index_status not in (" ", "?"))
            if e.index_status not in (" ", "?"):
                staged_items.append(item)
                self._staged_paths.append(e.path)
            if e.worktree_status != " " or e.index_status == "?":
                unstaged_items.append(item)
                self._unstaged_paths.append(e.path)
        if staged_items:
            root = QTreeWidgetItem([f"Staged ({len(staged_items)})"])
            for item in staged_items:
                root.addChild(item)
            self.tree.addTopLevelItem(root)
            root.setExpanded(True)
        if unstaged_items:
            root = QTreeWidgetItem([f"Unstaged ({len(unstaged_items)})"])
            for item in unstaged_items:
                root.addChild(item)
            self.tree.addTopLevelItem(root)
            root.setExpanded(True)

    def _refresh_branches(self) -> None:
        self.branch_combo.clear()
        if not self._adapter:
            return
        try:
            overview = self._adapter.branch_overview()
        except Exception:
            return
        for name in overview["local"]:
            self.branch_combo.addItem(name)
        if overview["remote"]:
            for name in overview["remote"]:
                self.branch_combo.addItem(name)
        index = self.branch_combo.findText(overview["current"])
        if index >= 0:
            self.branch_combo.setCurrentIndex(index)

    def _refresh_history(self) -> None:
        self.history_tree.clear()
        if not self._adapter or not self._adapter.is_repo():
            return
        try:
            commits = self._adapter.log(20)
        except Exception:
            return
        for c in commits:
            label = f"{c['hash'][:7]}  {c['subject']}  ({c['author']}, {c['date']})"
            item = QTreeWidgetItem([label])
            item.setData(0, ROLE_INDEX, c["hash"])
            item.setToolTip(0, f"{c['hash']}\n{c['author']} · {c['date']}\n{c['subject']}")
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

    def _show_diff(self, item: QTreeWidgetItem, _column: int) -> None:
        path = item.data(0, ROLE_INDEX)
        staged = bool(item.data(0, ROLE_STAGED))
        if not path or not self._adapter or not self._adapter.is_repo():
            return
        try:
            diff_text = self._adapter.diff(path, staged=staged)
        except Exception as exc:
            diff_text = f"Error loading diff: {exc}"
        self.diff_view.setPlainText(diff_text)

    def _show_commit_diff(self, item: QTreeWidgetItem, _column: int) -> None:
        commit_hash = item.data(0, ROLE_INDEX)
        if not commit_hash or not self._adapter:
            return
        try:
            proc = self._adapter._run(["show", "--no-color", "--no-ext-diff", commit_hash])
            diff_text = proc.stdout
        except Exception as exc:
            diff_text = f"Error loading commit: {exc}"
        self.diff_view.setPlainText(diff_text)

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
        menu.addAction("View diff", lambda: self._show_diff(item, 0))
        menu.exec(self.tree.viewport().mapToGlobal(pos))
