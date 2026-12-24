"""Multi-tab editor container."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import (
    QApplication,
    QFileDialog,
    QFont,
    QHBoxLayout,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QSize,
    QStackedWidget,
    Qt,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.diff_view import SideBySideDiffView, UnifiedDiffHighlighter
from aura.ui.widgets.file_icons import file_icon, ui_icon


class _DiffTabView(QWidget):
    """Diff tab with unified/side-by-side toggle; opens the source file."""

    open_file_requested = Signal(str)

    def __init__(self, tokens: dict | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.file_path = ""
        self._diff_text = ""
        self._tokens: dict = tokens or {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(8, 4, 8, 0)
        bar.addStretch(1)
        self._view_toggle = QToolButton()
        self._view_toggle.setObjectName("diffViewToggle")
        self._view_toggle.setAutoRaise(True)
        self._view_toggle.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._view_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        menu = QMenu(self._view_toggle)
        self._unified_action = menu.addAction("Unified")
        self._split_action = menu.addAction("Side by Side")
        self._view_toggle.setMenu(menu)
        bar.addWidget(self._view_toggle)
        layout.addLayout(bar)

        self._stack = QStackedWidget()
        self._unified = QPlainTextEdit()
        self._unified.setReadOnly(True)
        self._unified.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self._unified.setFont(font)
        self._unified._diff_highlighter = UnifiedDiffHighlighter(self._unified.document(), self._tokens)  # noqa: SLF001
        self._split = SideBySideDiffView()
        self._stack.addWidget(self._unified)
        self._stack.addWidget(self._split)
        layout.addWidget(self._stack, 1)

        self._unified_action.triggered.connect(lambda: self._set_mode(0))
        self._split_action.triggered.connect(lambda: self._set_mode(1))
        self._set_mode(0)

        for child in (self._unified, self._split, *self._split.findChildren(QWidget)):
            child.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        etype = event.type()
        if etype == event.Type.MouseButtonDblClick and self.file_path:
            self.open_file_requested.emit(self.file_path)
            return True
        if etype == event.Type.ContextMenu:
            self._show_context_menu(event.globalPos())
            return True
        return super().eventFilter(obj, event)

    def _show_context_menu(self, pos) -> None:
        menu = QMenu(self)
        if self.file_path:
            menu.addAction("Open File", lambda: self.open_file_requested.emit(self.file_path))
            menu.addSeparator()
        menu.addAction("Copy", self._copy_current)
        menu.exec(pos)

    def _copy_current(self) -> None:
        if self._stack.currentWidget() is self._split:
            QApplication.clipboard().setText(self._diff_text)
        else:
            self._unified.selectAll()
            self._unified.copy()
            cursor = self._unified.textCursor()
            cursor.clearSelection()
            self._unified.setTextCursor(cursor)

    def _set_mode(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        self._unified_action.setCheckable(True)
        self._split_action.setCheckable(True)
        self._unified_action.setChecked(index == 0)
        self._split_action.setChecked(index == 1)
        icon = ui_icon("split", "#8b8e96", size=14) if index == 1 else ui_icon("unified", "#8b8e96", size=14)
        self._view_toggle.setIcon(icon)
        self._view_toggle.setText("Side by Side" if index == 1 else "Unified")

    def setPlainText(self, text: str) -> None:
        self._diff_text = text
        self._unified.setPlainText(text)
        self._unified._diff_highlighter.rehighlight()  # noqa: SLF001
        self._split.set_diff_text(text)

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self._unified.setStyleSheet(self._diff_stylesheet(tokens))
        self._unified._diff_highlighter.set_tokens(tokens)  # noqa: SLF001
        self._split.set_tokens(tokens)

    @staticmethod
    def _diff_stylesheet(tokens: dict) -> str:
        return (
            f"QPlainTextEdit {{ background:{tokens.get('editor_bg', '#1e1e1e')}; "
            f"color:{tokens.get('text', '#ddd')}; border:none; padding:8px 10px; }}"
        )


class EditorTabs(QTabWidget):
    current_file_changed = Signal(str)
    cursor_position_changed = Signal(int, int)
    file_saved = Signal(str)
    file_closed = Signal(str)
    ai_action_requested = Signal(str, str, str)  # action, file_path, code
    diff_file_open_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("editorTabs")
        self._tokens = DEFAULT_TOKENS
        self._editor_preferences = ("JetBrains Mono", 11, 4, False)
        self._completion_settings: tuple[bool, str, str] | None = None
        self._completion_suppressed = None
        self._diff_tabs: dict[str, QPlainTextEdit] = {}
        self.workspace_root = ""
        self.setTabsClosable(True)
        self.setMovable(True)
        self.setDocumentMode(True)
        self.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.tabBar().setIconSize(QSize(16, 16))
        self.tabCloseRequested.connect(self.close_tab)
        self.currentChanged.connect(self._on_current_changed)
        self._build_welcome_overlay()
        self.currentChanged.connect(lambda _i: self._update_welcome())
        self._build_welcome_overlay()
        self.currentChanged.connect(lambda _i: self._update_welcome())

    def _build_welcome_overlay(self) -> None:
        """Cursor-style empty-state pane shown when no tabs are open."""
        from aura.branding import APP_DISPLAY_NAME

        bs = chr(92)  # single backslash, keeps the shortcut literal intact
        self._welcome = QWidget(self)
        self._welcome.setObjectName("welcomeOverlay")
        lay = QVBoxLayout(self._welcome)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.addStretch(1)

        logo = QLabel("K")
        logo.setObjectName("welcomeLogo")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(logo)

        title = QLabel(APP_DISPLAY_NAME)
        title.setObjectName("welcomeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)

        items = QLabel(
            "Open Folder \u2014 Ctrl+Shift+O\n"
            "Open File \u2014 Ctrl+O\n"
            "New File \u2014 Ctrl+N\n"
            "Command Palette \u2014 Ctrl+K\n"
            "Split Editor \u2014 Ctrl+" + bs
        )
        items.setObjectName("welcomeItem")
        items.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(items)

        lay.addStretch(1)
        self._welcome.hide()
        self._update_welcome()

    def _update_welcome(self) -> None:
        """Show the welcome pane only when the last tab is closed."""
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome.setVisible(self.count() == 0)
            welcome.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome.setGeometry(self.rect())

    def _build_welcome_overlay(self) -> None:
        """Cursor-style empty-state pane shown when no tabs are open."""
        from aura.branding import APP_DISPLAY_NAME

        bs = chr(92)  # single backslash, keeps the shortcut literal intact
        self._welcome = QWidget(self)
        self._welcome.setObjectName("welcomeOverlay")
        lay = QVBoxLayout(self._welcome)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.addStretch(1)

        logo = QLabel("K")
        logo.setObjectName("welcomeLogo")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(logo)

        title = QLabel(APP_DISPLAY_NAME)
        title.setObjectName("welcomeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)

        items = QLabel(
            "Open Folder \u2014 Ctrl+Shift+O\n"
            "Open File \u2014 Ctrl+O\n"
            "New File \u2014 Ctrl+N\n"
            "Command Palette \u2014 Ctrl+K\n"
            "Split Editor \u2014 Ctrl+" + bs
        )
        items.setObjectName("welcomeItem")
        items.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(items)

        lay.addStretch(1)
        self._welcome.hide()
        self._update_welcome()

    def _update_welcome(self) -> None:
        """Show the welcome pane only when the last tab is closed."""
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome.setVisible(self.count() == 0)
            welcome.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome.setGeometry(self.rect())

    def set_workspace_root(self, root: str) -> None:
        """Update the breadcrumb base for all open editors."""
        self.workspace_root = root or ""
        for editor in self._editors():
            editor.set_workspace_root(self.workspace_root)

    def set_theme(self, tokens: dict) -> None:
        """Apply a theme to all open editors and to editors opened later."""
        self._tokens = tokens
        for editor in self._editors():
            editor.apply_theme(tokens)
        for view in self._diff_tabs.values():
            view.apply_theme(tokens)

    def set_preferences(self, font_family: str, font_size: int, tab_width: int, word_wrap: bool) -> None:
        self._editor_preferences = (font_family, font_size, tab_width, word_wrap)
        for editor in self._editors():
            self._apply_preferences(editor)

    def set_completion_settings(self, enabled: bool, model: str, base_url: str, suppressed=None) -> None:
        """Ghost-text settings for current and future editors (Phase 5)."""
        self._completion_settings = (bool(enabled), model, base_url)
        self._completion_suppressed = suppressed
        for editor in self._editors():
            editor.configure_completion(enabled, model, base_url, suppressed)

    # -- open / create -------------------------------------------------
    def open_file(self, path: str, line: int | None = None) -> CodeEditor:
        normalized = str(Path(path).resolve())
        for i in range(self.count()):
            editor = self.widget(i)
            if isinstance(editor, CodeEditor) and editor.path and str(Path(editor.path).resolve()) == normalized:
                self.setCurrentIndex(i)
                if line:
                    editor.goto_line(line)
                return editor
        editor = CodeEditor(normalized, self, tokens=self._tokens, workspace_root=self.workspace_root)
        self._apply_preferences(editor)
        self._wire_editor(editor)
        index = self.addTab(editor, Path(normalized).name)
        self.setTabIcon(index, file_icon(normalized, 16))
        self.setCurrentIndex(index)
        self.setTabToolTip(index, normalized)
        self.current_file_changed.emit(normalized)
        if line:
            editor.goto_line(line)
        return editor

    def new_untitled(self) -> CodeEditor:
        editor = CodeEditor(None, self, tokens=self._tokens, workspace_root=self.workspace_root)
        self._apply_preferences(editor)
        self._wire_editor(editor)
        index = self.addTab(editor, "Untitled")
        self.setTabIcon(index, file_icon("Untitled", 16))
        self.setCurrentIndex(index)
        return editor

    # -- diff tabs -----------------------------------------------------
    def open_diff(self, key: str, title: str, diff_text: str, icon_path: str = "") -> QPlainTextEdit:
        """Open (or focus) a read-only unified-diff tab, e.g. from the Git panel."""
        for existing_key, view in list(self._diff_tabs.items()):
            if self.indexOf(view) < 0:
                del self._diff_tabs[existing_key]
            elif existing_key == key:
                view.setPlainText(diff_text)
                self.setCurrentIndex(self.indexOf(view))
                return view
        view = _DiffTabView(self._tokens)
        view.file_path = icon_path
        view.setObjectName("editorDiffView")
        view.apply_theme(self._tokens)
        view.setPlainText(diff_text)
        view.open_file_requested.connect(self.diff_file_open_requested.emit)
        index = self.addTab(view, title)
        icon = file_icon(icon_path or title)
        if not icon.isNull():
            self.setTabIcon(index, icon)
        self.setTabToolTip(index, title)
        self._diff_tabs[key] = view
        self.setCurrentIndex(index)
        return view

    @staticmethod
    def _diff_stylesheet(tokens: dict) -> str:
        return (
            f"QPlainTextEdit {{ background:{tokens.get('editor_bg', '#1e1e1e')}; "
            f"color:{tokens.get('text', '#ddd')}; border:none; padding:8px 10px; }}"
        )

    def _wire_editor(self, editor: CodeEditor) -> None:
        editor.text_changed.connect(lambda e=editor: self._update_tab_title(e))
        editor.cursor_position_changed.connect(self.cursor_position_changed.emit)
        editor.ai_action_requested.connect(self.ai_action_requested.emit)
        editor.definition_reached.connect(self._on_definition_reached)

    def _apply_preferences(self, editor: CodeEditor) -> None:
        family, size, tab_width, word_wrap = self._editor_preferences
        editor.set_font(family, size)
        editor.set_tab_width(tab_width)
        editor.set_word_wrap(word_wrap)
        if self._completion_settings is not None:
            enabled, model, base_url = self._completion_settings
            editor.configure_completion(enabled, model, base_url, self._completion_suppressed)

    # -- lookup --------------------------------------------------------
    def current_editor(self) -> CodeEditor | None:
        widget = self.currentWidget()
        return widget if isinstance(widget, CodeEditor) else None

    def editor_for_path(self, path: str) -> CodeEditor | None:
        target = str(Path(path).resolve())
        for i in range(self.count()):
            editor = self.widget(i)
            if isinstance(editor, CodeEditor) and editor.path and str(Path(editor.path).resolve()) == target:
                return editor
        return None

    def open_paths(self) -> list[str]:
        return [e.path for e in self._editors() if e.path]

    def _editors(self) -> list[CodeEditor]:
        return [self.widget(i) for i in range(self.count()) if isinstance(self.widget(i), CodeEditor)]

    def workspace_diagnostics(self, *, limit: int = 40) -> list[dict]:
        """Aggregate LSP diagnostics across all open editors.

        Returns dicts with ``path``, 1-based ``line``/``column``, ``severity``
        (LSP: 1=error, 2=warning, 3=info, 4=hint), ``message`` and ``source``.
        Errors sort before warnings/infos.
        """
        out: list[dict] = []
        for editor in self._editors():
            path = editor.path or ""
            for diag in editor.lsp_diagnostics():
                out.append({"path": path, **diag})
        out.sort(key=lambda d: (d["severity"] != 1, d["path"], d["line"]))
        return out[:limit]

    def workspace_diagnostics_text(self, *, limit: int = 40, max_chars: int = 4000) -> str:
        """Render aggregated LSP diagnostics as compact text for prompts."""
        rows = self.workspace_diagnostics(limit=limit)
        if not rows:
            return ""
        sev_names = {1: "error", 2: "warning", 3: "info", 4: "hint"}
        lines = [
            f"{r['path']}:{r['line']}:{r['column']} "
            f"{sev_names.get(r['severity'], 'info')}: {r['message']}"
            for r in rows
        ]
        text = "\n".join(lines)
        return text[:max_chars]

    # -- close / save --------------------------------------------------
    def close_tab(self, index: int) -> None:
        widget = self.widget(index)
        if not isinstance(widget, CodeEditor):
            # Non-editor tabs (e.g. git diff views) close without prompts.
            for key, view in list(self._diff_tabs.items()):
                if view is widget:
                    del self._diff_tabs[key]
            self.removeTab(index)
            widget.deleteLater()
            return
        editor = widget
        if editor.is_dirty():
            name = Path(editor.path).name if editor.path else "Untitled"
            res = QMessageBox.question(
                self,
                "Unsaved Changes",
                f"Save changes to {name}?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if res == QMessageBox.StandardButton.Cancel:
                return
            if res == QMessageBox.StandardButton.Save and not self.save_editor(editor):
                return
        path = editor.path
        self.removeTab(index)
        editor._stop_lsp()
        editor.deleteLater()
        if path:
            self.file_closed.emit(path)

    def close_all(self) -> bool:
        for i in reversed(range(self.count())):
            before = self.count()
            self.close_tab(i)
            if self.count() == before:
                return False  # user cancelled
        return True

    def save_editor(self, editor: CodeEditor | None = None) -> bool:
        editor = editor or self.current_editor()
        if editor is None:
            return False
        if not editor.path:
            return self.save_editor_as(editor)
        try:
            path = editor.save()
        except OSError as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))
            return False
        self._update_tab_title(editor)
        self.file_saved.emit(path)
        return True

    def save_editor_as(self, editor: CodeEditor | None = None) -> bool:
        editor = editor or self.current_editor()
        if editor is None:
            return False
        start = editor.path or str(Path.home())
        path, _ = QFileDialog.getSaveFileName(self, "Save File As", start)
        if not path:
            return False
        try:
            saved = editor.save(path)
        except OSError as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))
            return False
        self._update_tab_title(editor)
        self.file_saved.emit(saved)
        return True

    def save_all(self) -> None:
        for editor in self._editors():
            if editor.is_dirty():
                self.save_editor(editor)

    def _on_definition_reached(self, path: str, line: int, column: int) -> None:
        """Jump to a definition: open the target file at the given location."""
        self.open_file(path, line)

    def any_dirty(self) -> bool:
        return any(e.is_dirty() for e in self._editors())

    # -- external changes ----------------------------------------------
    def handle_external_change(self, path: str) -> None:
        """Reload a tab if the file changed on disk and the buffer is clean."""
        editor = self.editor_for_path(path)
        if editor is not None:
            editor.reload_from_disk()

    def handle_external_delete(self, path: str) -> None:
        editor = self.editor_for_path(path)
        if editor is None:
            return
        if editor.is_dirty():
            res = QMessageBox.question(
                self,
                "File Deleted",
                f"{Path(path).name} was deleted outside the editor. Close its unsaved tab?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return
        index = self.indexOf(editor)
        self.removeTab(index)
        editor.deleteLater()

    # -- internals -----------------------------------------------------
    def _update_tab_title(self, editor: CodeEditor) -> None:
        index = self.indexOf(editor)
        if index < 0:
            return
        name = Path(editor.path).name if editor.path else "Untitled"
        if editor.is_dirty():
            name = f"● {name}"
        self.setTabText(index, name)
        if editor.path:
            self.setTabToolTip(index, editor.path)

    def _on_current_changed(self, index: int) -> None:
        editor = self.widget(index)
        if isinstance(editor, CodeEditor):
            if editor.path:
                self.current_file_changed.emit(editor.path)
            cursor = editor.editor.textCursor()
            self.cursor_position_changed.emit(cursor.blockNumber() + 1, cursor.positionInBlock() + 1)
