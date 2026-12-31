"""Editor cursor, language, indentation and encoding status handlers for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.core.lsp_client import language_id_for_path
from aura.ui.qt import QMenu, QObject, QRunnable, QThreadPool, Signal


class _BlameSignals(QObject):
    done = Signal(str, int, object)  # path, line, info


class _BlameWorker(QRunnable):
    """Runs ``git blame`` for one line off the GUI thread."""

    def __init__(self, path: str, line: int, root: str) -> None:
        super().__init__()
        self.path = path
        self.line = line
        self.root = root
        self.signals = _BlameSignals()

    def run(self) -> None:  # noqa: D102 (QRunnable API)
        info = None
        try:
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(self.root)
            if adapter.is_repo():
                repo = adapter.repo_root()
                if repo:
                    try:
                        rel = (
                            Path(self.path)
                            .resolve()
                            .relative_to(Path(repo).resolve())
                            .as_posix()
                        )
                        info = adapter.blame_line(rel, self.line)
                    except (ValueError, OSError):
                        info = None
        except Exception:
            info = None
        try:
            self.signals.done.emit(self.path, self.line, info)
        except RuntimeError:
            pass


class MainWindowEditorStatusMixin:
    def _update_cursor_status(self, line: int, col: int) -> None:
        label = getattr(self, "cursor_label", None)
        if label is not None:
            text = f"Ln {line}, Col {col}"
            editor = self._active_editor()
            widget = getattr(editor, "editor", None) if editor is not None else None
            cursor = widget.textCursor() if widget is not None else None
            if cursor is not None and cursor.hasSelection():
                selected = len(cursor.selectedText())
                if selected:
                    text += f" ({selected} selected)"
            label.setText(text)
        outline = getattr(self, "outline_view", None)
        if outline is not None:
            outline.highlight_line(line)
        self._cursor_position = (int(line or 1), int(col or 1))
        timer = getattr(self, "_blame_timer", None)
        if timer is not None:
            timer.start()

    def _refresh_blame_status(self) -> None:
        label = getattr(self, "blame_label", None)
        if label is None:
            return
        editor = self._active_editor()
        path = getattr(editor, "path", None) if editor is not None else None
        if not path or not Path(path).is_file():
            label.setText("")
            label.setToolTip("")
            label.setVisible(False)
            self._last_blame_info = None
            return
        line = int(getattr(self, "_cursor_position", (1, 1))[0] or 1)
        key = (str(path), line)
        if key in self._blame_cache:
            self._apply_blame_info(label, self._blame_cache[key])
            return
        # Never block cursor movement on git blame: show nothing until the
        # background lookup answers, then apply it only if the caret stayed put.
        label.setText("")
        label.setToolTip("")
        label.setVisible(False)
        self._last_blame_info = None
        root = getattr(self.state.workspace, "root", "") or str(Path(path).parent)
        worker = _BlameWorker(str(path), line, str(root))
        worker.signals.done.connect(self._on_blame_ready)
        self._blame_worker = worker
        QThreadPool.globalInstance().start(worker)

    def _on_blame_ready(self, path: str, line: int, info: object) -> None:
        if len(self._blame_cache) > 200:
            self._blame_cache.clear()
        self._blame_cache[(str(path), int(line))] = info
        editor = self._active_editor()
        current = getattr(editor, "path", None) if editor is not None else None
        current_line = int(getattr(self, "_cursor_position", (1, 1))[0] or 1)
        if current != path or current_line != int(line):
            return
        label = getattr(self, "blame_label", None)
        if label is not None:
            self._apply_blame_info(label, info)

    def _apply_blame_info(self, label, info) -> None:
        self._last_blame_info = info
        if not info or not isinstance(info, dict):
            label.setText("")
            label.setToolTip("")
            label.setVisible(False)
            return
        from datetime import datetime

        stamp = int(info.get("timestamp") or 0)
        when = ""
        if stamp:
            try:
                when = datetime.fromtimestamp(stamp).strftime("%b %d")
            except (OSError, OverflowError, ValueError):
                when = ""
        author = str(info.get("author") or "")
        summary = str(info.get("summary") or "")
        short_hash = str(info.get("hash") or "")[:8]
        text = f"{author}, {when}" if when else author
        if summary:
            text = f"{text} • {summary}" if text else summary
        label.setText(text[:48])
        label.setToolTip(f"{short_hash}  {author}  {when}\n{summary}".strip())
        label.setVisible(bool(text))

    def _on_blame_clicked(self) -> None:
        info = getattr(self, "_last_blame_info", None)
        if not info:
            self.statusBar().showMessage("No blame information for this line", 2000)
            return
        text = f"{str(info.get('hash') or '')[:10]}  {info.get('author', '')}  {info.get('summary', '')}"
        self.output_panel.log(text, "Git Blame")
        self.statusBar().showMessage(text, 4000)

    def _update_lang_status(self, path: str) -> None:
        label = getattr(self, "lang_label", None)
        if label is None:
            return
        editor = self._active_editor()
        override = editor.language_mode() if editor is not None and hasattr(editor, "language_mode") else ""
        lang_id = override or (language_id_for_path(path) if path else None)
        label.setText(self._LANGUAGE_NAMES.get(lang_id or "", "Plain Text"))
        self._update_editor_meta_status()
        self._refresh_problems()
        timer = getattr(self, "_blame_timer", None)
        if timer is not None:
            timer.start()

    def _mark_active_editor_group(self) -> None:
        """Light the active group's pane rim and quiet the inactive ones."""
        try:
            active = self._active_editor_group()
        except Exception:
            return
        groups = self._editor_groups()
        multiple = sum(1 for group in groups if group.isVisible()) > 1
        for group in groups:
            want = group is active
            if hasattr(group, "set_active_focus"):
                group.set_active_focus(want)
            if hasattr(group, "set_group_veil"):
                group.set_group_veil(multiple and not want)
            if bool(group.property("activeGroup")) == want:
                continue
            group.setProperty("activeGroup", want)
            style = group.style()
            if style is not None:
                style.unpolish(group)
                style.polish(group)
            group.update()

    def _sync_editor_context(self) -> None:
        """Mirror the active file's identity into the workspace context bar."""
        toolbar = getattr(self, "editor_toolbar", None)
        self._mark_active_editor_group()
        if toolbar is None:
            return
        try:
            group = self._active_editor_group()
            editor = group.current_editor() if group is not None else None
        except Exception:
            group = None
            editor = None
        path = str(getattr(editor, "path", "") or "") if editor is not None else ""
        if editor is None or not path:
            toolbar.set_context("No file open", "Start a file or open a folder", "")
            return
        name = Path(path).name
        rel = group.relative_path_for(path) if group is not None else name
        parent = Path(rel).parent
        detail = "" if str(parent) in ("", ".") else parent.as_posix()
        if len(detail) > 36:
            detail = "\u2026/" + detail[-32:].lstrip("/")
        override = editor.language_mode() if hasattr(editor, "language_mode") else ""
        lang_id = override or language_id_for_path(path)
        badge = self._LANGUAGE_NAMES.get(lang_id or "", "Plain Text")
        toolbar.set_context(name, detail, badge, path=path)

    def _sync_editor_toolbar_state(self) -> None:
        """Reflect editor config toggles on the context bar's checkable tools."""
        toolbar = getattr(self, "editor_toolbar", None)
        if toolbar is None:
            return
        cfg = self.state.config_service.config.editor
        toolbar.set_button_checked("word_wrap", bool(getattr(cfg, "word_wrap", False)))
        toolbar.set_button_checked("minimap", bool(getattr(cfg, "minimap", True)))

    def _show_language_menu(self) -> None:
        menu = QMenu(self)
        for lang_id, label in sorted(self._LANGUAGE_NAMES.items(), key=lambda item: item[1].lower()):
            action = menu.addAction(label)
            action.triggered.connect(
                lambda _checked=False, lid=lang_id: self._apply_language_mode(lid)
            )
        menu.addSeparator()
        plain = menu.addAction("Plain Text")
        plain.triggered.connect(lambda _checked=False: self._apply_language_mode("plaintext"))
        menu.exec(self.mapToGlobal(self.lang_label.rect().bottomLeft()))

    def _apply_language_mode(self, language_id: str) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to change language mode", 2500)
            return
        editor.set_language_mode(language_id)
        display = self._LANGUAGE_NAMES.get(language_id, "Plain Text")
        if getattr(self, "lang_label", None) is not None:
            self.lang_label.setText(display)
        self.statusBar().showMessage(f"Language mode set to {display}", 2500)

    def _update_editor_meta_status(self) -> None:
        """Indentation, encoding and EOL of the active editor (VS Code parity)."""
        indent_label = getattr(self, "indent_label", None)
        eol_label = getattr(self, "eol_label", None)
        encoding_label = getattr(self, "encoding_label", None)
        if indent_label is None or eol_label is None:
            return
        cfg = self.state.config_service.config
        width = int(getattr(cfg.editor, "tab_width", 4) or 4)
        editor = self._active_editor()
        uses_tabs = False
        encoding = "utf-8"
        eol = "\n"
        if editor is not None:
            try:
                width = editor.tab_width()
                uses_tabs = editor.uses_tabs()
                encoding = editor.encoding_name()
                eol = editor.eol()
            except Exception:
                pass
        indent_label.setText(f"{'Tabs' if uses_tabs else 'Spaces'}: {width}")
        indent_label.setToolTip("Indentation of the active editor — click to change")
        eol_label.setText("CRLF" if eol == "\r\n" else "LF")
        eol_label.setToolTip("End of line sequence — click to change")
        if encoding_label is not None:
            encoding_label.setText(self._encoding_display(encoding))
            encoding_label.setToolTip("File encoding — click to change")

    _ENCODING_CHOICES = (
        ("UTF-8", "utf-8"),
        ("UTF-8 with BOM", "utf-8-sig"),
        ("UTF-16 LE", "utf-16"),
        ("ISO-8859-1", "latin-1"),
    )

    def _encoding_display(self, encoding: str) -> str:
        for label, code in self._ENCODING_CHOICES:
            if code == encoding:
                return label
        return "UTF-8"

    def _show_indent_menu(self) -> None:
        editor = self._active_editor()
        menu = QMenu(self)
        for width in (2, 4, 8):
            action = menu.addAction(f"Indent Using Spaces: {width}")
            action.setCheckable(True)
            action.setChecked(editor is not None and not editor.uses_tabs() and editor.tab_width() == width)
            action.triggered.connect(lambda _checked=False, w=width: self._apply_indent(w, False))
        menu.addSeparator()
        for width in (2, 4, 8):
            action = menu.addAction(f"Indent Using Tabs: {width}")
            action.setCheckable(True)
            action.setChecked(editor is not None and editor.uses_tabs() and editor.tab_width() == width)
            action.triggered.connect(lambda _checked=False, w=width: self._apply_indent(w, True))
        menu.addSeparator()
        to_spaces = menu.addAction("Convert Indentation to Spaces")
        to_spaces.setEnabled(editor is not None)
        to_spaces.triggered.connect(lambda: self._convert_indentation(False))
        to_tabs = menu.addAction("Convert Indentation to Tabs")
        to_tabs.setEnabled(editor is not None)
        to_tabs.triggered.connect(lambda: self._convert_indentation(True))
        menu.addSeparator()
        detect_action = menu.addAction("Detect Indentation from Content")
        detect_action.setEnabled(editor is not None)
        detect_action.triggered.connect(self._detect_indentation)
        menu.exec(self.mapToGlobal(self.indent_label.rect().bottomLeft()))

    def _detect_indentation(self) -> None:
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "detect_indentation"):
            return
        detected = editor.detect_indentation()
        if detected is None:
            self.statusBar().showMessage("Could not detect indentation from content", 2500)
            return
        width, use_tabs = detected
        self.state.config_service.config.editor.tab_width = int(width)
        self.state.config_service.save()
        self._update_editor_meta_status()
        self.statusBar().showMessage(
            f"Detected indentation: {'Tabs' if use_tabs else 'Spaces'}: {width}", 2500
        )

    def _convert_indentation(self, use_tabs: bool) -> None:
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "convert_indentation"):
            self.statusBar().showMessage("Open a file to convert indentation", 2500)
            return
        changed = editor.convert_indentation(bool(use_tabs))
        target = "Tabs" if use_tabs else "Spaces"
        self.statusBar().showMessage(f"Converted indentation to {target} in {changed} line(s)", 2500)

    def _apply_indent(self, width: int, use_tabs: bool) -> None:
        self.state.config_service.config.editor.tab_width = int(width)
        self.state.config_service.save()
        for group in self._editor_groups():
            for i in range(group.count()):
                editor = group.widget(i)
                if editor is not None and hasattr(editor, "set_tab_width"):
                    editor.set_tab_width(width)
                    editor.set_use_tabs(use_tabs)
        self._update_editor_meta_status()
        self.statusBar().showMessage(
            f"Indentation set to {'Tabs' if use_tabs else 'Spaces'}: {width}", 2500
        )

    def _show_encoding_menu(self) -> None:
        menu = QMenu(self)
        editor = self._active_editor()
        current = editor.encoding_name() if editor is not None else "utf-8"
        for label, code in self._ENCODING_CHOICES:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(code == current)
            action.triggered.connect(lambda _checked=False, c=code: self._apply_encoding(c))
        menu.exec(self.mapToGlobal(self.encoding_label.rect().bottomLeft()))

    def _apply_encoding(self, encoding: str) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to change encoding", 2500)
            return
        editor.set_encoding(encoding)
        self._update_editor_meta_status()
        self.statusBar().showMessage(f"Encoding set to {self._encoding_display(encoding)}", 2500)

    def _show_eol_menu(self) -> None:
        menu = QMenu(self)
        editor = self._active_editor()
        current = editor.eol() if editor is not None else "\n"
        for label, value in (("LF", "\n"), ("CRLF", "\r\n")):
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(value == current)
            action.triggered.connect(lambda _checked=False, v=value: self._apply_eol(v))
        menu.exec(self.mapToGlobal(self.eol_label.rect().bottomLeft()))

    def _apply_eol(self, eol: str) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to change line endings", 2500)
            return
        editor.set_eol(eol)
        self._update_editor_meta_status()
        label = "CRLF" if eol == "\r\n" else "LF"
        self.statusBar().showMessage(f"End of line sequence set to {label}", 2500)
