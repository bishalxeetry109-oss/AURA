"""Search panel for workspace text search."""
from __future__ import annotations

import os
from pathlib import Path

from aura.ui.qt import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QObject,
    QPushButton,
    QRunnable,
    QSize,
    QThreadPool,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)
from aura.ui.widgets.file_icons import file_icon
from aura.ui.widgets.primitives import SectionHeader


class SearchSignals(QObject):
    result = Signal(str, int, str)
    finished = Signal(int)
    error = Signal(str)


class SearchWorker(QRunnable):
    def __init__(self, roots: list[str], query: str) -> None:
        super().__init__()
        self.roots = roots
        self.query = query
        self.signals = SearchSignals()
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        count = 0
        try:
            q = self.query.lower()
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
                            if path.stat().st_size > 1_000_000:
                                continue
                            text = path.read_text(encoding="utf-8", errors="ignore")
                        except Exception:
                            continue
                        for i, line in enumerate(text.splitlines(), 1):
                            if q in line.lower():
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
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QWidget()
        toolbar.setObjectName("panelToolbar")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(12, 8, 12, 8)
        tb.setSpacing(8)
        tb.addWidget(SectionHeader("Search"))
        tb.addStretch(1)
        self.status = QLabel("Ready")
        self.status.setObjectName("chip")
        self.status.setProperty("state", "idle")
        tb.addWidget(self.status)
        layout.addWidget(toolbar)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(12, 10, 12, 10)
        body_layout.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.query_edit = QLineEdit()
        self.query_edit.setObjectName("searchBar")
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.setPlaceholderText("Search in workspace…")
        self.query_edit.returnPressed.connect(self.start_search)
        row.addWidget(self.query_edit, 1)
        self.search_btn = QPushButton("Search")
        self.search_btn.setObjectName("compactButton")
        self.search_btn.setProperty("primary", True)
        self.search_btn.clicked.connect(self.start_search)
        row.addWidget(self.search_btn)
        body_layout.addLayout(row)

        replace_row = QHBoxLayout()
        replace_row.setSpacing(8)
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
        body_layout.addLayout(replace_row)

        self.results = QTreeWidget()
        self.results.setObjectName("flatTree")
        self.results.setIconSize(QSize(16, 16))
        self.results.setHeaderLabels(["File", "Line", "Text"])
        self.results.setColumnWidth(0, 260)
        self.results.setColumnWidth(1, 56)
        self.results.itemDoubleClicked.connect(self._open_result)
        body_layout.addWidget(self.results, 1)
        layout.addWidget(body, 1)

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

    def start_search(self) -> None:
        query = self.query_edit.text().strip()
        if not query or not self._roots:
            self._set_status("Open a workspace and enter a query.", "warn")
            return
        self.results.clear()
        self._set_status("Searching…", "busy")
        self.search_btn.setEnabled(False)
        worker = SearchWorker(self._roots, query)
        worker.signals.result.connect(self._add_result)
        worker.signals.finished.connect(self._on_finished)
        worker.signals.error.connect(self._on_error)
        self._worker = worker
        self._pool.start(worker)

    @Slot(str, int, str)
    def _add_result(self, path: str, line: int, text: str) -> None:
        rel = path
        for root in self._roots:
            try:
                rel = os.path.relpath(path, root)
                break
            except ValueError:
                continue
        item = QTreeWidgetItem([rel, str(line), text])
        icon = file_icon(path)
        if not icon.isNull():
            item.setIcon(0, icon)
        item.setToolTip(0, path)
        item.setData(0, 256, path)
        item.setData(1, 256, line)
        self.results.addTopLevelItem(item)

    @Slot(int)
    def _on_finished(self, count: int) -> None:
        self.search_btn.setEnabled(True)
        self._set_status(f"{count} result(s)", "done" if count else "idle")

    @Slot(str)
    def _on_error(self, err: str) -> None:
        self.search_btn.setEnabled(True)
        self._set_status(f"Error: {err}", "fail")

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
        esc = chr(92)
        literal = replacement.replace(esc, esc + esc)
        pattern = re.compile(re.escape(query), re.IGNORECASE)
        changed_files = 0
        changed_lines = 0
        for path in sorted(paths):
            try:
                text = Path(path).read_text(encoding="utf-8", errors="surrogateescape")
                new_text, n = pattern.subn(literal, text)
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
