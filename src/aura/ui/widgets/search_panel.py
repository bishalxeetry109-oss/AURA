"""Search panel for workspace text search."""
from __future__ import annotations

import os
import re
from pathlib import Path

from aura.ui.qt import (
    QEvent,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QObject,
    QPushButton,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)
from aura.ui.theme.tokens import muted_color
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.file_icons import file_icon, ui_icon
from aura.ui.widgets.sidebar_3d import CompactRowDelegate

_SearchResultDelegate = CompactRowDelegate


class SearchSignals(QObject):
    result = Signal(str, int, str)
    finished = Signal(int)
    error = Signal(str)


def parse_path_globs(value: str) -> list[str]:
    """Split a comma/newline separated include/exclude field into patterns."""
    return [part.strip() for part in re.split(r"[,\n]", value or "") if part.strip()]


def path_matches_globs(rel_path: str, patterns: list[str]) -> bool:
    """VS Code-style include/exclude glob match over a workspace-relative path."""
    import fnmatch

    rel = rel_path.replace("\\", "/").lstrip("./").lower()
    name = rel.rsplit("/", 1)[-1]
    for raw in patterns:
        pattern = raw.replace("\\", "/").lstrip("./").lower()
        if not pattern:
            continue
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(name, pattern):
            return True
        if not any(char in pattern for char in "*?[") and (
            rel == pattern or rel.startswith(pattern.rstrip("/") + "/")
        ):
            return True
    return False


def build_search_pattern(
    query: str,
    *,
    case_sensitive: bool = False,
    whole_word: bool = False,
    regex: bool = False,
) -> re.Pattern[str]:
    """Compile the workspace search query with VS Code-style options."""
    flags = 0 if case_sensitive else re.IGNORECASE
    body = query if regex else re.escape(query)
    if whole_word:
        body = rf"\b(?:{body})\b"
    return re.compile(body, flags)


def apply_preserve_case(match_text: str, replacement: str) -> str:
    if not match_text:
        return replacement
    if match_text.isupper():
        return replacement.upper()
    if match_text.islower():
        return replacement.lower()
    if match_text[:1].isupper() and match_text[1:].islower():
        return replacement[:1].upper() + replacement[1:].lower()
    return replacement


class SearchWorker(QRunnable):
    def __init__(
        self,
        roots: list[str],
        query: str,
        *,
        case_sensitive: bool = False,
        whole_word: bool = False,
        regex: bool = False,
        include: list[str] | None = None,
        exclude: list[str] | None = None,
    ) -> None:
        super().__init__()
        self.roots = roots
        self.query = query
        self.case_sensitive = case_sensitive
        self.whole_word = whole_word
        self.regex = regex
        self.include = list(include or [])
        self.exclude = list(exclude or [])
        self.signals = SearchSignals()
        self._cancelled = False
        try:
            self._pattern = build_search_pattern(
                query,
                case_sensitive=case_sensitive,
                whole_word=whole_word,
                regex=regex,
            )
        except re.error as exc:
            self._pattern = None
            self._compile_error = str(exc)

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        count = 0
        if self._pattern is None:
            self.signals.error.emit(f"Invalid regular expression: {getattr(self, '_compile_error', '')}")
            return
        try:
            skip_dirs = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build"}
            for root in self.roots:
                if self._cancelled:
                    break
                for dirpath, dirs, files in os.walk(root):
                    dirs[:] = [d for d in dirs if d not in skip_dirs]
                    if self._cancelled:
                        break
                    for name in files:
                        if self._cancelled:
                            break
                        path = Path(dirpath) / name
                        try:
                            rel = os.path.relpath(str(path), root)
                        except ValueError:
                            rel = name
                        if self.exclude and path_matches_globs(rel, self.exclude):
                            continue
                        if self.include and not path_matches_globs(rel, self.include):
                            continue
                        try:
                            if path.stat().st_size > 1_000_000:
                                continue
                            text = path.read_text(encoding="utf-8", errors="ignore")
                        except Exception:
                            continue
                        for i, line in enumerate(text.splitlines(), 1):
                            if self._pattern.search(line):
                                self.signals.result.emit(str(path), i, line.strip()[:300])
                                count += 1
                                if count >= 500:
                                    self.signals.finished.emit(count)
                                    return
            self.signals.finished.emit(count)
        except Exception as exc:
            self.signals.error.emit(str(exc))


class SearchPanel(QWidget):
    file_open_requested = Signal(str, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root = ""
        self._roots: list[str] = []
        self._pool = QThreadPool.globalInstance()
        self._worker: SearchWorker | None = None
        self._search_history: list[str] = []
        self._history_index = -1
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        body = QWidget()
        body.setObjectName("searchPanelBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(8, 6, 8, 6)
        body_layout.setSpacing(4)

        header = QFrame()
        header.setObjectName("searchPanelHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(4)

        row = QHBoxLayout()
        row.setSpacing(4)
        self.query_edit = QLineEdit()
        self.query_edit.setObjectName("searchBar")
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.setPlaceholderText("Search in workspace\u2026")
        self.query_edit.returnPressed.connect(self.start_search)
        self.query_edit.installEventFilter(self)
        row.addWidget(self.query_edit, 1)
        self.search_btn = QToolButton()
        self.search_btn.setObjectName("searchOptionButton")
        self.search_btn.setProperty("primary", True)
        self.search_btn.setText("Go")
        self.search_btn.setToolTip("Search workspace")
        self.search_btn.clicked.connect(self.start_search)
        row.addWidget(self.search_btn)
        header_layout.addLayout(row)

        options_row = QHBoxLayout()
        options_row.setSpacing(2)
        self.case_button = QToolButton()
        self.case_button.setObjectName("searchOptionButton")
        self.case_button.setText("Aa")
        self.case_button.setCheckable(True)
        self.case_button.setToolTip("Match Case")
        self.case_button.toggled.connect(self._on_option_changed)
        options_row.addWidget(self.case_button)
        self.word_button = QToolButton()
        self.word_button.setObjectName("searchOptionButton")
        self.word_button.setText("ab")
        self.word_button.setCheckable(True)
        self.word_button.setToolTip("Match Whole Word")
        self.word_button.toggled.connect(self._on_option_changed)
        options_row.addWidget(self.word_button)
        self.regex_button = QToolButton()
        self.regex_button.setObjectName("searchOptionButton")
        self.regex_button.setText(".*")
        self.regex_button.setCheckable(True)
        self.regex_button.setToolTip("Use Regular Expression")
        self.regex_button.toggled.connect(self._on_option_changed)
        options_row.addWidget(self.regex_button)
        self.preserve_case_button = QToolButton()
        self.preserve_case_button.setObjectName("searchOptionButton")
        self.preserve_case_button.setText("AB")
        self.preserve_case_button.setCheckable(True)
        self.preserve_case_button.setToolTip("Preserve Case")
        self.preserve_case_button.setAccessibleName("Preserve Case")
        options_row.addWidget(self.preserve_case_button)
        options_row.addStretch(1)
        self.expand_all_button = QToolButton()
        self.expand_all_button.setObjectName("searchOptionButton")
        self.expand_all_button.setToolTip("Expand all file groups")
        self.expand_all_button.setAccessibleName("Expand all file groups")
        self.expand_all_button.setIcon(ui_icon("expand_all", muted_color(), size=14))
        self.expand_all_button.setIconSize(QSize(14, 14))
        self.expand_all_button.clicked.connect(self.results_expand_all)
        options_row.addWidget(self.expand_all_button)
        self.collapse_all_button = QToolButton()
        self.collapse_all_button.setObjectName("searchOptionButton")
        self.collapse_all_button.setToolTip("Collapse all file groups")
        self.collapse_all_button.setAccessibleName("Collapse all file groups")
        self.collapse_all_button.setIcon(ui_icon("collapse_all", muted_color(), size=14))
        self.collapse_all_button.setIconSize(QSize(14, 14))
        self.collapse_all_button.clicked.connect(self.results_collapse_all)
        options_row.addWidget(self.collapse_all_button)
        self.replace_toggle = QToolButton()
        self.replace_toggle.setObjectName("searchOptionButton")
        self.replace_toggle.setText("\u21c4")
        self.replace_toggle.setCheckable(True)
        self.replace_toggle.setToolTip("Toggle Replace")
        self.replace_toggle.toggled.connect(self._toggle_replace_row)
        options_row.addWidget(self.replace_toggle)
        header_layout.addLayout(options_row)

        self.replace_row = QWidget()
        self.replace_row.setObjectName("searchReplaceBar")
        replace_row = QHBoxLayout(self.replace_row)
        replace_row.setContentsMargins(0, 0, 0, 0)
        replace_row.setSpacing(4)
        self.replace_edit = QLineEdit()
        self.replace_edit.setObjectName("searchBar")
        self.replace_edit.setPlaceholderText("Replace with\u2026")
        self.replace_edit.returnPressed.connect(self.replace_all)
        replace_row.addWidget(self.replace_edit, 1)
        self.replace_btn = QPushButton("Replace All")
        self.replace_btn.setObjectName("compactButton")
        self.replace_btn.setToolTip("Replace all matches in the found files")
        self.replace_btn.clicked.connect(self.replace_all)
        replace_row.addWidget(self.replace_btn)
        self.replace_row.setVisible(False)
        header_layout.addWidget(self.replace_row)

        self.include_edit = QLineEdit()
        self.include_edit.setObjectName("searchFilterInput")
        self.include_edit.setPlaceholderText("files to include (e.g. *.py, src/**)")
        self.include_edit.setClearButtonEnabled(True)
        self.include_edit.returnPressed.connect(self.start_search)
        header_layout.addWidget(self.include_edit)
        self.exclude_edit = QLineEdit()
        self.exclude_edit.setObjectName("searchFilterInput")
        self.exclude_edit.setPlaceholderText("files to exclude (e.g. *.min.js, tests/**)")
        self.exclude_edit.setClearButtonEnabled(True)
        self.exclude_edit.returnPressed.connect(self.start_search)
        header_layout.addWidget(self.exclude_edit)
        body_layout.addWidget(header)

        self.status = QLabel("Ready")
        self.status.setObjectName("searchStatus")
        self.status.setProperty("state", "idle")
        body_layout.addWidget(self.status)

        self.results = QTreeWidget()
        self.results.setObjectName("searchResultsTree")
        self.results.setIconSize(QSize(16, 16))
        self.results.setHeaderHidden(True)
        self.results.setColumnCount(1)
        self.results.setIndentation(12)
        self.results.setMouseTracking(True)
        self.results.setItemDelegate(_SearchResultDelegate(self.results))
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._results_shade = ScrollEdgeShade(self.results)
        self.results.header().setStretchLastSection(True)
        self.results.itemDoubleClicked.connect(self._open_result)
        self.results.itemActivated.connect(self._open_result)
        body_layout.addWidget(self.results, 1)
        layout.addWidget(body, 1)
        self._file_items: dict[str, QTreeWidgetItem] = {}
        self.empty_state = DepthEmptyState(
            "search",
            "Search the workspace",
            "Enter a query to find text across files.",
            parent=self.results.viewport(),
        )
        self.results.viewport().installEventFilter(self)
        self._show_search_empty(
            "Search the workspace",
            "Enter a query to find text across files.",
            "search",
        )

    def _show_search_empty(self, title: str, subtitle: str, icon_name: str = "search") -> None:
        self.empty_state.set_content(title, subtitle, icon_name)
        self._position_empty_state()
        self.empty_state.show()
        self.empty_state.raise_()

    def _hide_search_empty(self) -> None:
        self.empty_state.hide()

    def _position_empty_state(self) -> None:
        viewport = self.results.viewport()
        width = max(200, min(340, viewport.width() - 24))
        height = min(176, max(136, viewport.height() - 16))
        x = (viewport.width() - width) // 2
        y = max(4, (viewport.height() - height) // 2 - 10)
        self.empty_state.setGeometry(x, y, width, height)

    def results_expand_all(self) -> None:
        self.results.expandAll()

    def results_collapse_all(self) -> None:
        self.results.collapseAll()

    def _toggle_replace_row(self, checked: bool) -> None:
        self.replace_row.setVisible(checked)
        if checked:
            self.replace_edit.setFocus()

    def _on_option_changed(self, _checked: bool = False) -> None:
        if self.query_edit.text().strip() and self._roots:
            self.start_search()

    def _search_options(self) -> dict:
        return {
            "case_sensitive": bool(getattr(self, "case_button", None) and self.case_button.isChecked()),
            "whole_word": bool(getattr(self, "word_button", None) and self.word_button.isChecked()),
            "regex": bool(getattr(self, "regex_button", None) and self.regex_button.isChecked()),
        }

    def _filter_options(self) -> dict:
        return {
            "include": parse_path_globs(getattr(self, "include_edit", None) and self.include_edit.text() or ""),
            "exclude": parse_path_globs(getattr(self, "exclude_edit", None) and self.exclude_edit.text() or ""),
        }

    def _set_status(self, text: str, state: str = "idle") -> None:
        self.status.setText(text)
        self.status.setProperty("state", state)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def set_root(self, path: str | list[str]) -> None:
        if isinstance(path, list):
            self._roots = [p for p in path if p]
            self._root = self._roots[0] if self._roots else ""
        else:
            self._root = path or ""
            self._roots = [self._root] if self._root else []

    def _remember_search(self, query: str) -> None:
        if not query:
            return
        if query in self._search_history:
            self._search_history.remove(query)
        self._search_history.append(query)
        del self._search_history[:-20]
        self._history_index = -1

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        results = getattr(self, "results", None)
        if (
            results is not None
            and obj is results.viewport()
            and event.type() == QEvent.Type.Resize
            and hasattr(self, "empty_state")
        ):
            self._position_empty_state()
        if obj is getattr(self, "query_edit", None) and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Escape:
                if self.query_edit.text():
                    self.query_edit.clear()
                results = getattr(self, "results", None)
                if results is not None:
                    results.setFocus()
                return True
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self._search_history:
                if key == Qt.Key.Key_Up:
                    if self._history_index == -1:
                        self._history_index = len(self._search_history) - 1
                    else:
                        self._history_index = max(0, self._history_index - 1)
                elif self._history_index != -1:
                    self._history_index = min(len(self._search_history) - 1, self._history_index + 1)
                else:
                    return True
                self.query_edit.setText(self._search_history[self._history_index])
                return True
        return super().eventFilter(obj, event)

    def start_search(self) -> None:
        query = self.query_edit.text().strip()
        if not query or not self._roots:
            self._set_status("Open a workspace and enter a query.", "warn")
            return
        self._remember_search(query)
        self.results.clear()
        self._file_items.clear()
        self._hide_search_empty()
        self._set_status("Searching…", "busy")
        self.search_btn.setEnabled(False)
        previous = getattr(self, "_worker", None)
        if previous is not None:
            previous.cancel()
        self._generation = getattr(self, "_generation", 0) + 1
        generation = self._generation
        worker = SearchWorker(
            self._roots, query, **self._search_options(), **self._filter_options()
        )
        worker.signals.result.connect(
            lambda path, line, text, g=generation: g == self._generation
            and self._alive()
            and self._add_result(path, line, text)
        )
        worker.signals.finished.connect(
            lambda count, g=generation: g == self._generation
            and self._alive()
            and self._on_finished(count)
        )
        worker.signals.error.connect(
            lambda err, g=generation: g == self._generation and self._alive() and self._on_error(err)
        )
        self._worker = worker
        self._pool.start(worker)

    def _alive(self) -> bool:
        """False once Qt has deleted the panel (a worker finished late)."""
        try:
            from shiboken6 import isValid

            return (
                isValid(self)
                and isValid(self.search_btn)
                and isValid(self.results)
            )
        except Exception:
            try:
                return self.search_btn is not None and self.results is not None
            except RuntimeError:
                return False

    @Slot(str, int, str)
    def _add_result(self, path: str, line: int, text: str) -> None:
        rel = path
        for root in self._roots:
            try:
                rel = os.path.relpath(path, root)
                break
            except ValueError:
                continue
        group = self._file_items.get(path)
        if group is None:
            rel_display = rel.replace("\\", "/")
            group = QTreeWidgetItem(self.results, [rel_display])
            icon = file_icon(path)
            if not icon.isNull():
                group.setIcon(0, icon)
            group.setToolTip(0, rel)
            group.setData(0, 256, path)
            font = group.font(0)
            font.setBold(True)
            group.setFont(0, font)
            self._file_items[path] = group
        count = group.childCount() + 1
        group.setText(0, f"{group.toolTip(0).replace(chr(92), '/')}   {count}")
        child = QTreeWidgetItem(group, [f"{line}   {text}"])
        child.setToolTip(0, f"{rel}:{line}")
        child.setData(0, 256, path)
        child.setData(1, 256, line)
        group.setExpanded(True)

    @Slot(int)
    def _on_finished(self, count: int) -> None:
        self.search_btn.setEnabled(True)
        self.results.expandAll()
        files = len(self._file_items)
        summary = f"{count} result{'s' if count != 1 else ''} in {files} file{'s' if files != 1 else ''}"
        self._set_status(summary if count else "No results", "done" if count else "idle")
        if count:
            self._hide_search_empty()
        else:
            self._show_search_empty(
                "No results",
                "Try a broader query or adjust the include and exclude filters.",
                "search",
            )

    @Slot(str)
    def _on_error(self, err: str) -> None:
        self.search_btn.setEnabled(True)
        self._set_status(f"Error: {err}", "fail")
        self._show_search_empty("Search failed", str(err), "search")

    def replace_all(self) -> None:
        """Replace every match of the query across the current result files."""
        import re

        query = self.query_edit.text()
        replacement = self.replace_edit.text()
        if not query:
            self._set_status("Enter a search query first.", "warn")
            return
        paths: set[str] = set()
        for i in range(self.results.topLevelItemCount()):
            item = self.results.topLevelItem(i)
            path = item.data(0, 256)
            if path:
                paths.add(str(path))
        if not paths:
            self._set_status("Run a search first.", "warn")
            return
        res = QMessageBox.question(
            self,
            "Replace in Files",
            f"Replace all matches of {query!r} with {replacement!r} in {len(paths)} file(s)?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if res != QMessageBox.StandardButton.Yes:
            return
        try:
            pattern = build_search_pattern(query, **self._search_options())
        except re.error as exc:
            self._set_status(f"Invalid regular expression: {exc}", "fail")
            return
        preserve_case = bool(
            getattr(self, "preserve_case_button", None)
            and self.preserve_case_button.isChecked()
        )
        if preserve_case:
            substitute = lambda match: apply_preserve_case(match.group(0), replacement)  # noqa: E731
        else:
            substitute = lambda _match: replacement  # noqa: E731
        changed_files = 0
        changed_lines = 0
        for path in sorted(paths):
            try:
                text = Path(path).read_text(encoding="utf-8", errors="surrogateescape")
                new_text, n = pattern.subn(substitute, text)
            except Exception:
                continue
            if not n:
                continue
            try:
                Path(path).write_text(new_text, encoding="utf-8", errors="surrogateescape")
            except Exception:
                continue
            changed_files += 1
            changed_lines += n
        self._set_status(
            f"Replaced {changed_lines} occurrence(s) in {changed_files} file(s)", "done"
        )
        self.start_search()

    def _open_result(self, item: QTreeWidgetItem) -> None:
        path = item.data(0, 256)
        line = item.data(1, 256)
        if path:
            self.file_open_requested.emit(str(path), int(line or 1))
