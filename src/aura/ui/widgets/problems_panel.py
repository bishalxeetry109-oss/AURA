"""VS Code-style Problems panel: diagnostics aggregated from all editors."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import (
    QAbstractItemView,
    QApplication,
    QColor,
    QEvent,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMenu,
    QPainter,
    QRectF,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    Qt,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.sidebar_3d import paint_glass_slab


class _ProblemsRowDelegate(QStyledItemDelegate):
    """Paint one full-width glass slab per hovered or selected problem row."""

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802 (Qt API)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hovered:
            if index.column() == 0:
                table = self.parent()
                viewport = table.viewport() if hasattr(table, "viewport") else None
                row_width = float(viewport.width() - 8) if viewport is not None else float(option.rect.width())
                rect = QRectF(4.0, option.rect.top() + 1.5, max(8.0, row_width), option.rect.height() - 3.0)
                if rect.width() > 8.0 and rect.height() > 8.0:
                    painter.save()
                    paint_glass_slab(
                        painter,
                        rect,
                        active_tokens(),
                        radius=8.0,
                        lift=0.8 if hovered and not selected else 0.0,
                        active=selected,
                        sheen=0.42 if hovered and not selected else None,
                    )
                    painter.restore()
            quiet = QStyleOptionViewItem(option)
            quiet.state &= ~(QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected)
            super().paint(painter, quiet, index)
            return
        super().paint(painter, option, index)

_SEVERITY_LABELS = {1: "Error", 2: "Warning", 3: "Information", 4: "Hint"}


class _SeverityItem(QTableWidgetItem):
    """Sort severity by rank instead of alphabetically."""

    def __lt__(self, other) -> bool:
        if isinstance(other, _SeverityItem):
            return int(self.data(256) or 0) < int(other.data(256) or 0)
        return super().__lt__(other)


def pick_next_problem(
    rows: list[dict],
    current_path: str,
    current_line: int,
    step: int = 1,
) -> dict | None:
    """Pick the next (step > 0) or previous (step < 0) problem from a cursor."""
    if not rows:
        return None
    ordered = sorted(
        rows,
        key=lambda r: (
            str(r.get("path", "")).lower(),
            int(r.get("line", 1) or 1),
            int(r.get("column", 1) or 1),
        ),
    )
    current_key = (str(current_path or "").lower(), int(current_line or 1))
    if step >= 0:
        for row in ordered:
            key = (str(row.get("path", "")).lower(), int(row.get("line", 1) or 1))
            if key > current_key:
                return row
        return ordered[0]
    for row in reversed(ordered):
        key = (str(row.get("path", "")).lower(), int(row.get("line", 1) or 1))
        if key < current_key:
            return row
    return ordered[-1]


class ProblemsPanel(QWidget):
    """Flat table of ``{path, line, column, severity, message, source}`` rows."""

    problem_activated = Signal(str, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("problemsPanel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        toolbar = QWidget(self)
        toolbar.setObjectName("problemsToolbar")
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(8, 4, 8, 4)
        bar.setSpacing(4)
        self.filter_edit = QLineEdit(toolbar)
        self.filter_edit.setObjectName("problemsFilterInput")
        self.filter_edit.setPlaceholderText("Filter problems\u2026")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.filter_edit.installEventFilter(self)
        bar.addWidget(self.filter_edit, 1)
        self.errors_button = QToolButton(toolbar)
        self.errors_button.setObjectName("problemsSeverityButton")
        self.errors_button.setText("Errors")
        self.errors_button.setToolTip("Show errors")
        self.errors_button.setCheckable(True)
        self.errors_button.setChecked(True)
        self.errors_button.toggled.connect(self._apply_filter)
        bar.addWidget(self.errors_button)
        self.warnings_button = QToolButton(toolbar)
        self.warnings_button.setObjectName("problemsSeverityButton")
        self.warnings_button.setText("Warnings")
        self.warnings_button.setToolTip("Show warnings")
        self.warnings_button.setCheckable(True)
        self.warnings_button.setChecked(True)
        self.warnings_button.toggled.connect(self._apply_filter)
        bar.addWidget(self.warnings_button)
        lay.addWidget(toolbar)

        self.table = QTableWidget(0, 5, self)
        self.table.setObjectName("problemsTable")
        self.table.setMouseTracking(True)
        self.table.setItemDelegate(_ProblemsRowDelegate(self.table))
        self.table.setHorizontalHeaderLabels(["Severity", "Message", "Source", "File", "Line"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSortingEnabled(True)
        self.table.sortItems(0, Qt.SortOrder.AscendingOrder)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.cellDoubleClicked.connect(self._on_row_activated)
        self.table.cellActivated.connect(self._on_row_activated)
        lay.addWidget(self.table)
        self._rows: list[dict] = []
        self.empty_state = DepthEmptyState(
            "check",
            "No problems",
            "Diagnostics from your editor and language servers will appear here.",
            parent=self.table.viewport(),
        )
        self.table.viewport().installEventFilter(self)
        self._sync_empty_state()

    def set_problems(self, rows: list[dict]) -> None:
        self._rows = list(rows)
        errors, warnings = self.counts()
        self.errors_button.setText(f"Errors · {errors}" if errors else "Errors")
        self.warnings_button.setText(f"Warnings · {warnings}" if warnings else "Warnings")
        self._apply_filter()

    def _sync_empty_state(self) -> None:
        if self.table.rowCount() > 0:
            self.empty_state.hide()
            return
        if self._rows:
            self.empty_state.set_content(
                "No visible problems",
                "Adjust the filter or severity toggles to see hidden diagnostics.",
                "check",
            )
        else:
            self.empty_state.set_content(
                "No problems",
                "Diagnostics from your editor and language servers will appear here.",
                "check",
            )
        self._position_empty_state()
        self.empty_state.show()
        self.empty_state.raise_()

    def _position_empty_state(self) -> None:
        viewport = self.table.viewport()
        width = max(200, min(340, viewport.width() - 24))
        height = min(176, max(136, viewport.height() - 16))
        x = (viewport.width() - width) // 2
        y = max(4, (viewport.height() - height) // 2 - 10)
        self.empty_state.setGeometry(x, y, width, height)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        table = getattr(self, "table", None)
        filter_edit = getattr(self, "filter_edit", None)
        if table is not None and obj is table.viewport() and event.type() == QEvent.Type.Resize:
            self._position_empty_state()
        if (
            table is not None
            and filter_edit is not None
            and obj is filter_edit
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
        ):
            if filter_edit.text():
                filter_edit.clear()
            table.setFocus()
            return True
        return super().eventFilter(obj, event)

    def _apply_filter(self, _value=None) -> None:
        query = self.filter_edit.text().strip().lower()
        show_errors = self.errors_button.isChecked()
        show_warnings = self.warnings_button.isChecked()
        sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        for row in self._rows:
            severity = int(row.get("severity", 1) or 1)
            if severity == 1 and not show_errors:
                continue
            if severity == 2 and not show_warnings:
                continue
            if severity not in (1, 2) and not (show_errors or show_warnings):
                continue
            path = str(row.get("path", "") or "")
            message = str(row.get("message", ""))
            haystack = f"{message} {Path(path).name} {path} {row.get('source', '')}".lower()
            if query and query not in haystack:
                continue
            index = self.table.rowCount()
            self.table.insertRow(index)
            items = [
                _SeverityItem(_SEVERITY_LABELS.get(severity, "Info")),
                QTableWidgetItem(message),
                QTableWidgetItem(str(row.get("source", "") or "")),
                QTableWidgetItem(Path(path).name if path else ""),
                QTableWidgetItem(str(row.get("line", ""))),
            ]
            tokens = active_tokens()
            severity_color = {
                1: str(tokens.get("error") or "#f06464"),
                2: str(tokens.get("warning") or "#f4b544"),
                3: str(tokens.get("accent_soft") or "#8aabf9"),
                4: str(tokens.get("text_muted") or "#8b8e96"),
            }.get(severity, str(tokens.get("text_muted") or "#8b8e96"))
            icon_name = "alert" if severity in (1, 2) else "info"
            items[0].setIcon(ui_icon(icon_name, severity_color, size=13))
            items[0].setForeground(QColor(severity_color))
            items[0].setData(256, severity)
            items[3].setToolTip(path)
            items[1].setData(256, row)
            for column, item in enumerate(items):
                self.table.setItem(index, column, item)
        self.table.setSortingEnabled(sorting)
        self._sync_empty_state()

    def counts(self) -> tuple[int, int]:
        errors = sum(1 for row in self._rows if int(row.get("severity", 1) or 1) == 1)
        warnings = sum(1 for row in self._rows if int(row.get("severity", 1) or 1) == 2)
        return errors, warnings

    def _problem_at_row(self, row: int) -> dict:
        item = self.table.item(row, 1)
        if item is not None:
            problem = item.data(256)
            if isinstance(problem, dict):
                return problem
        return self._rows[row] if 0 <= row < len(self._rows) else {}

    def _copy_problem_field(self, row: int, field: str) -> None:
        problem = self._problem_at_row(row)
        value = str(problem.get(field, "") or "")
        if value:
            QApplication.clipboard().setText(value)

    def _show_context_menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        if row < 0:
            return
        menu = QMenu(self)
        menu.addAction("Copy Message", lambda: self._copy_problem_field(row, "message"))
        menu.addAction("Copy File Path", lambda: self._copy_problem_field(row, "path"))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _on_row_activated(self, row: int, column: int) -> None:
        item = self.table.item(row, 1)
        if item is None:
            return
        problem = item.data(256)
        if not isinstance(problem, dict):
            problem = self._rows[row] if 0 <= row < len(self._rows) else {}
        path = str(problem.get("path", "") or "")
        if path:
            self.problem_activated.emit(path, int(problem.get("line", 1) or 1))
