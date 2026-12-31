"""VS Code-style Go to Symbol in Workspace (Ctrl+T) palette."""
from __future__ import annotations

import os
from pathlib import Path

from aura.core.symbol_index import _LANG_BY_SUFFIX, _is_secret, extract_symbols
from aura.ui.qt import (
    QObject,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    Signal,
)
from aura.ui.widgets.command_palette import _FloatingPalette, _fuzzy_score, _PaletteRow

_SKIP_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".idea", ".vscode", ".next",
}
_MAX_FILES = 4000
_MAX_FILE_BYTES = 512_000


class _ScanSignals(QObject):
    done = Signal(int)


class _SymbolScanWorker(QRunnable):
    def __init__(self, roots: list[str], limit: int = _MAX_FILES) -> None:
        super().__init__()
        self.roots = roots
        self.limit = limit
        self.signals = _ScanSignals()
        self.symbols: list[tuple[str, str, str, int, str]] = []  # name, kind, path, line, sig

    def run(self) -> None:
        scanned = 0
        results: list[tuple[str, str, str, int, str]] = []
        for root in self.roots:
            base = Path(root)
            if not base.is_dir():
                continue
            for dirpath, dirs, files in os.walk(base):
                dirs[:] = [d for d in sorted(dirs) if d not in _SKIP_DIRS]
                for name in sorted(files):
                    if scanned >= self.limit:
                        break
                    path = Path(dirpath) / name
                    if path.suffix.lower() not in _LANG_BY_SUFFIX or _is_secret(name):
                        continue
                    try:
                        if path.stat().st_size > _MAX_FILE_BYTES:
                            continue
                        text = path.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    scanned += 1
                    try:
                        rel = path.relative_to(base).as_posix()
                    except ValueError:
                        rel = name
                    for symbol in extract_symbols(text, rel):
                        results.append(
                            (symbol.name, symbol.kind, str(path), symbol.line_start, symbol.signature)
                        )
                if scanned >= self.limit:
                    break
        self.symbols = results
        self.signals.done.emit(len(results))


class WorkspaceSymbolDialog(_FloatingPalette):
    symbol_selected = Signal(str, int)

    def __init__(self, roots: list[str] | str, parent=None) -> None:
        super().__init__(parent, "workspaceSymbolDialog", "Go to Symbol in Workspace")
        self._roots = [roots] if isinstance(roots, str) else [r for r in roots if r]
        self._symbols: list[tuple[str, str, str, int, str]] = []
        self._worker: _SymbolScanWorker | None = None
        self._scanned = False
        self.input.setPlaceholderText("Search symbols across the workspace")
        self.prefix.setText("#")

    def scan_now(self) -> list[tuple[str, str, str, int, str]]:
        worker = _SymbolScanWorker(self._roots)
        worker.run()
        self._symbols = list(worker.symbols)
        self._scanned = True
        self._filter()
        return list(self._symbols)

    def _start_scan(self) -> None:
        if self._scanned or self._worker is not None:
            return
        worker = _SymbolScanWorker(self._roots)
        worker.signals.done.connect(self._on_scan_done)
        self._worker = worker
        QThreadPool.globalInstance().start(worker)

    def _on_scan_done(self, _count: int) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            self._symbols = list(worker.symbols)
        self._scanned = True
        self._filter()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self._start_scan()
        self._filter()

    def set_symbols(self, symbols: list[tuple[str, str, str, int, str]]) -> None:
        self._symbols = list(symbols)
        self._scanned = True
        self._filter()

    def _filter(self) -> None:
        query = self.input.text().strip()
        self.list.clear()
        if query == "":
            rows = sorted(self._symbols, key=lambda s: (s[0].lower(), s[2].lower()))
            shown = rows[:80]
        else:
            scored = []
            for sym in self._symbols:
                name, _kind, path, _line, _sig = sym
                rel = os.path.basename(path)
                score = max(
                    _fuzzy_score(query, name),
                    _fuzzy_score(query, name) + 10 if name.lower().startswith(query.lower()) else 0,
                    _fuzzy_score(query, f"{name} {rel}"),
                )
                if score:
                    scored.append((score, sym))
            scored.sort(key=lambda item: (-item[0], item[1][0].lower()))
            shown = [sym for _score, sym in scored[:80]]
        for name, kind, path, line, signature in shown:
            rel = os.path.relpath(path, self._roots[0]) if self._roots else path
            self.list.addItem("")
            widget_item = self.list.item(self.list.count() - 1)
            widget_item.setData(Qt.ItemDataRole.UserRole, (path, line))
            widget_item.setToolTip(f"{name} — {kind}\n{path}:{line}\n{signature}")
            widget_item.setSizeHint(QSize(0, 28))
            row = _PaletteRow(name, f"{kind}  \u00b7  {rel}:{line}", file_path=path)
            self.list.setItemWidget(widget_item, row)
        if not shown:
            self._add_header(
                "Scanning workspace symbols\u2026" if not self._scanned else "No symbols found"
            )
        self._select_first_selectable()

    def _activate_current(self) -> None:
        self._on_item_activated(self.list.currentItem())

    def _on_item_activated(self, item) -> None:
        if item is None or not (item.flags() & Qt.ItemFlag.ItemIsSelectable):
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple) or len(data) != 2:
            return
        path, line = data
        if not path:
            return
        self.accept()
        self.symbol_selected.emit(str(path), int(line))
