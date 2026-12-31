"""Tasks & Test Explorer panel (Stage UI-17).

Discovers real project tasks and Python tests, runs them through the shared
process supervisor, and streams output. Nothing executes without a click.
"""
from __future__ import annotations

from pathlib import Path

from aura.core.process_supervisor import ProcessSupervisor
from aura.core.task_runner import ProjectTask, TaskRun, TaskRunner, discover_tasks
from aura.core.test_explorer import (
    TestItem,
    build_pytest_task,
    discover_tests,
    failures_to_problems,
    parse_pytest_summary,
)
from aura.ui.qt import (
    QComboBox,
    QEvent,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QObject,
    QPlainTextEdit,
    QPushButton,
    QRunnable,
    QSplitter,
    Qt,
    QThreadPool,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.sidebar_3d import CompactRowDelegate

_TaskRowDelegate = CompactRowDelegate


class _TestDiscoverySignals(QObject):
    done = Signal(str, object)


class _TestDiscoveryWorker(QRunnable):
    """Parses test files off the GUI thread so opening the tab stays responsive."""

    def __init__(self, root: str) -> None:
        super().__init__()
        self.root = root
        self.signals = _TestDiscoverySignals()

    def run(self) -> None:  # noqa: D102 (QRunnable API)
        try:
            tests = discover_tests(self.root)
        except Exception:
            tests = []
        try:
            self.signals.done.emit(self.root, tests)
        except RuntimeError:
            pass


class TasksPanel(QWidget):
    """Task runner + test tree + streamed output for one workspace root."""

    problems_changed = Signal(list)
    output_ready = Signal(str, str)
    open_requested = Signal(str, int)

    def __init__(self, supervisor: ProcessSupervisor | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("tasksPanel")
        self._runner = TaskRunner(supervisor)
        self._root = ""
        self._tasks: dict[str, ProjectTask] = {}
        self._tests: list[TestItem] = []
        self._tests_dirty = False
        self._tests_generation = 0
        self._test_worker: _TestDiscoveryWorker | None = None
        self._current_run: TaskRun | None = None
        self._last_failed_targets: list[str] = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QWidget(self)
        bar.setObjectName("panelToolbar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 5, 10, 5)
        row.setSpacing(6)
        self.status_label = QLabel("Tasks", bar)
        self.status_label.setObjectName("kali-text-muted")
        row.addWidget(self.status_label, 1)
        self.run_task_btn = QPushButton("Run task", bar)
        self.run_task_btn.setObjectName("compactButton")
        self.run_task_btn.setProperty("primary", True)
        self.run_task_btn.clicked.connect(self.run_selected_task)
        row.addWidget(self.run_task_btn)
        self.run_tests_btn = QPushButton("Run tests", bar)
        self.run_tests_btn.setObjectName("compactButton")
        self.run_tests_btn.clicked.connect(self.run_all_tests)
        row.addWidget(self.run_tests_btn)
        self.rerun_failed_btn = QPushButton("Rerun failed", bar)
        self.rerun_failed_btn.setObjectName("compactButton")
        self.rerun_failed_btn.clicked.connect(self.rerun_failed)
        row.addWidget(self.rerun_failed_btn)
        self.cancel_btn = QPushButton("Cancel", bar)
        self.cancel_btn.setObjectName("compactButton")
        self.cancel_btn.setProperty("danger", True)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_current)
        row.addWidget(self.cancel_btn)
        self.history_combo = QComboBox(bar)
        self.history_combo.setObjectName("tasksHistoryCombo")
        self.history_combo.setToolTip("Task run history — pick a run to view its output")
        self.history_combo.setMinimumWidth(120)
        self.history_combo.currentIndexChanged.connect(self._show_history_run)
        row.addWidget(self.history_combo)
        self.refresh_btn = QPushButton("Refresh", bar)
        self.refresh_btn.setObjectName("compactButton")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.refresh_btn)
        layout.addWidget(bar)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        left = QWidget(splitter)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(8, 6, 8, 6)
        left_layout.setSpacing(6)
        tasks_label = QLabel("PROJECT TASKS", left)
        tasks_label.setObjectName("panelTitle")
        left_layout.addWidget(tasks_label)
        self.tasks_list = QListWidget(left)
        self.tasks_list.setObjectName("tasksList")
        self.tasks_list.setMouseTracking(True)
        self.tasks_list.setItemDelegate(_TaskRowDelegate(self.tasks_list))
        self.tasks_list.itemDoubleClicked.connect(lambda _item: self.run_selected_task())
        left_layout.addWidget(self.tasks_list, 1)
        tests_label = QLabel("TESTS", left)
        tests_label.setObjectName("panelTitle")
        left_layout.addWidget(tests_label)
        self.tests_tree = QTreeWidget(left)
        self.tests_tree.setObjectName("testsTree")
        self.tests_tree.setMouseTracking(True)
        self.tests_tree.setItemDelegate(_TaskRowDelegate(self.tests_tree))
        self.tests_tree.setHeaderLabels(["Test", "Line"])
        self.tests_tree.setRootIsDecorated(True)
        self.tests_tree.itemDoubleClicked.connect(self._on_test_activated)
        self.tests_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tests_tree.customContextMenuRequested.connect(self._on_tests_context_menu)
        left_layout.addWidget(self.tests_tree, 2)

        out_box = QWidget(splitter)
        out_layout = QVBoxLayout(out_box)
        out_layout.setContentsMargins(0, 0, 0, 0)
        out_layout.setSpacing(0)
        self.output = QPlainTextEdit(out_box)
        self.output.setObjectName("tasksOutput")
        self.output.setReadOnly(True)
        self.output_empty = DepthEmptyState(
            "terminal",
            "No output yet",
            "Run a task or test to see its output here.",
            parent=out_box,
            emblem_size=44,
        )
        self.output_empty_page = QWidget(out_box)
        empty_layout = QVBoxLayout(self.output_empty_page)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.addStretch(1)
        empty_layout.addWidget(self.output_empty, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch(1)
        out_layout.addWidget(self.output_empty_page)
        out_layout.addWidget(self.output)
        self.output.setVisible(False)
        self.output.document().contentsChanged.connect(self._sync_output_empty)
        splitter.addWidget(left)
        splitter.addWidget(out_box)
        splitter.setSizes([320, 680])
        layout.addWidget(splitter, 1)

        self.tasks_empty = DepthEmptyState(
            "plan",
            "No project tasks",
            "",
            parent=self.tasks_list.viewport(),
            emblem_size=38,
        )
        self.tests_empty = DepthEmptyState(
            "check",
            "No tests found",
            "",
            parent=self.tests_tree.viewport(),
            emblem_size=38,
        )
        for view in (self.tasks_list.viewport(), self.tests_tree.viewport()):
            view.installEventFilter(self)
        self._sync_empty_states()

    # -- discovery ------------------------------------------------------
    def set_root(self, path: str) -> None:
        self._root = str(path or "")
        self.refresh()

    def refresh(self) -> None:
        self.tasks_list.clear()
        self.tests_tree.clear()
        self._tasks.clear()
        self._tests = []
        self._tests_dirty = bool(self._root)
        self._tests_generation += 1
        if not self._root:
            self.status_label.setText("Open a workspace to discover tasks")
            self._sync_empty_states()
            return
        tasks = discover_tasks(self._root)
        for task in tasks:
            self._tasks[task.id] = task
            item = QListWidgetItem(f"{task.label}")
            item.setData(Qt.ItemDataRole.UserRole, task.id)
            item.setToolTip(f"{' '.join(task.argv())}\n{task.source}")
            self.tasks_list.addItem(item)
        self._update_status(len(tasks))
        self._sync_empty_states()
        if self.isVisible():
            self._ensure_tests_discovered(background=True)

    def _ensure_tests_discovered(self, *, background: bool = False) -> None:
        if not self._tests_dirty:
            return
        if not self._root:
            self._tests_dirty = False
            self._apply_tests([])
            return
        if background and self._test_worker is None:
            generation = self._tests_generation
            worker = _TestDiscoveryWorker(self._root)
            worker.signals.done.connect(
                lambda root, tests, gen=generation: self._on_tests_discovered(root, tests, gen)
            )
            self._test_worker = worker
            QThreadPool.globalInstance().start(worker)
            return
        self._tests_dirty = False
        self._apply_tests(discover_tests(self._root))

    def _on_tests_discovered(self, root: str, tests, generation: int) -> None:
        self._test_worker = None
        if root != self._root or generation != self._tests_generation or not self._tests_dirty:
            if self._tests_dirty and self.isVisible():
                self._ensure_tests_discovered(background=True)
            return
        self._tests_dirty = False
        self._apply_tests(list(tests or []))

    def _apply_tests(self, tests: list[TestItem]) -> None:
        self._tests = tests
        self.tests_tree.clear()
        by_file: dict[str, QTreeWidgetItem] = {}
        for test in tests:
            parent = by_file.get(test.path)
            if parent is None:
                parent = QTreeWidgetItem(self.tests_tree, [test.path, ""])
                parent.setData(0, Qt.ItemDataRole.UserRole, test.path)
                by_file[test.path] = parent
            child = QTreeWidgetItem(parent, [test.name, str(test.line)])
            child.setData(0, Qt.ItemDataRole.UserRole, test.node_id)
            child.setData(1, Qt.ItemDataRole.UserRole, test.line)
        self.tests_tree.expandAll()
        self._update_status()
        self._sync_empty_states()

    def _update_status(self, task_count: int | None = None) -> None:
        count = len(self._tasks) if task_count is None else task_count
        label = f"{count} task{'s' if count != 1 else ''}"
        if not self._tests_dirty:
            tests = len(self._tests)
            label += f" · {tests} test{'s' if tests != 1 else ''}"
        self.status_label.setText(label)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._ensure_tests_discovered(background=True)

    def tasks(self) -> list[ProjectTask]:
        return list(self._tasks.values())

    def tests(self) -> list[TestItem]:
        self._ensure_tests_discovered()
        return list(self._tests)

    # -- execution ------------------------------------------------------
    def _start(self, task: ProjectTask) -> None:
        if self._runner.is_running():
            self.status_label.setText("Another task is already running")
            return
        self.output.appendPlainText(f"$ {' '.join(task.argv())}")
        self.cancel_btn.setEnabled(True)
        self.status_label.setText(f"Running: {task.label}")

        def on_output(stream: str, text: str) -> None:
            self.output.appendPlainText(text.rstrip("\n"))
            self.output_ready.emit(text, f"Task: {task.label}")

        def on_finished(run: TaskRun) -> None:
            self._on_finished(run, task)

        self._current_run = self._runner.run(task, on_output=on_output, on_finished=on_finished)

    def _show_history_run(self, index: int) -> None:
        run_id = self.history_combo.itemData(index)
        if not run_id:
            return
        run = self._runner.get(str(run_id))
        if run is None:
            return
        self.output.setPlainText(f"$ {run.command}\n{run.output}")

    def _on_finished(self, run: TaskRun, task: ProjectTask) -> None:
        self.cancel_btn.setEnabled(False)
        self.history_combo.blockSignals(True)
        self.history_combo.insertItem(0, f"{run.label} · {run.status}")
        self.history_combo.setItemData(0, run.id)
        self.history_combo.setCurrentIndex(0)
        self.history_combo.blockSignals(False)
        detail = f"{run.status} (exit {run.exit_code})" if run.exit_code is not None else run.status
        self.output.appendPlainText(f"[{detail} in {run.duration:.1f}s]")
        summary = parse_pytest_summary(run.output)
        counts = summary["counts"]
        if task.kind == "test":
            self.status_label.setText(
                f"Tests: {counts['passed']} passed, {counts['failed']} failed, {counts['skipped']} skipped"
            )
            failed = [f"{f['path']}::{f['name']}" if f["name"] else f["path"] for f in summary["failures"]]
            self._last_failed_targets = failed if run.status != "completed" else []
            if summary["failures"]:
                rows = failures_to_problems(summary["failures"], task.cwd)
                self.problems_changed.emit(rows)
        else:
            self.status_label.setText(f"{task.label}: {detail}")

    def run_task(self, task: ProjectTask) -> None:
        self._start(task)

    def _sync_empty_states(self) -> None:
        self._sync_empty(self.tasks_list, self.tasks_empty, 120)
        self._sync_empty(self.tests_tree, self.tests_empty, 120)

    def _sync_empty(self, view, state, min_height: int) -> None:
        count = view.topLevelItemCount() if hasattr(view, "topLevelItemCount") else view.count()
        if count > 0:
            state.hide()
            return
        viewport = view.viewport()
        width = max(160, min(300, viewport.width() - 20))
        height = max(min_height, min(160, viewport.height() - 12))
        x = (viewport.width() - width) // 2
        y = max(2, (viewport.height() - height) // 2 - 4)
        state.setGeometry(x, y, width, height)
        state.show()
        state.raise_()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.Resize and obj in (
            self.tasks_list.viewport(),
            self.tests_tree.viewport(),
        ):
            self._sync_empty_states()
        return super().eventFilter(obj, event)

    def _sync_output_empty(self) -> None:
        has_text = bool(self.output.toPlainText().strip())
        self.output.setVisible(has_text)
        self.output_empty_page.setVisible(not has_text)

    def run_selected_task(self) -> None:
        item = self.tasks_list.currentItem()
        if item is None:
            self.status_label.setText("Select a task to run")
            return
        task = self._tasks.get(str(item.data(Qt.ItemDataRole.UserRole)))
        if task is not None:
            self._start(task)

    def _on_tests_context_menu(self, pos) -> None:
        item = self.tests_tree.itemAt(pos)
        if item is None:
            return
        node = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
        if not node:
            return
        path = node.split("::", 1)[0]
        line = int(item.data(1, Qt.ItemDataRole.UserRole) or 1)
        menu = QMenu(self)
        menu.addAction("Open Test", lambda: self._open_test(path, line))
        menu.addAction("Run Test", lambda: self._run_pytest_target(node))
        menu.addAction("Copy Test Path", lambda: self._copy_test_path(path))
        menu.exec(self.tests_tree.viewport().mapToGlobal(pos))

    def _copy_test_path(self, rel_path: str) -> None:
        if not self._root or not rel_path:
            return
        from aura.ui.qt import QApplication

        QApplication.clipboard().setText(str(Path(self._root) / rel_path))

    def _open_test(self, rel_path: str, line: int) -> None:
        if not self._root or not rel_path:
            return
        self.open_requested.emit(str(Path(self._root) / rel_path), max(1, int(line)))

    def _on_test_activated(self, item: QTreeWidgetItem, _column: int) -> None:
        node = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
        if not node:
            return
        self._run_pytest_target(node)

    def _run_pytest_target(self, target: str) -> None:
        if not self._root:
            return
        task = build_pytest_task(self._root, target)
        self._start(task)

    def run_all_tests(self) -> None:
        if self._root:
            self._run_pytest_target("")

    def rerun_failed(self) -> None:
        if not self._last_failed_targets:
            self.status_label.setText("No failed tests to rerun")
            return
        self._run_pytest_target(" ".join(self._last_failed_targets))

    def cancel_current(self) -> None:
        if self._current_run is not None and self._runner.cancel(self._current_run.id):
            self.status_label.setText("Cancelling…")

    def history(self) -> list[TaskRun]:
        return self._runner.history()
