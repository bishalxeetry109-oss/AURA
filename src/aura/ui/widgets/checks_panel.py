"""Checks panel: verification presets, allowlisted commands, parsed diagnostics.

Ports the web IDE's Context & Checks inspector (client/src/components/
ContextInspectorPane.tsx): one-click verification presets (tsc, lint, build,
tests, git), an allowlisted free-form command runner, and a parsed
diagnostic list with click-to-jump.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import time

from aura.core.diagnostics import Diagnostic, format_diagnostics, parse_diagnostics
from aura.core.targeted_tests import targeted_pytest_command
from aura.ui.qt import (
    QEvent,
    QFont,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    Qt,
    QThread,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.primitives import SectionHeader
from aura.ui.widgets.sidebar_3d import CompactRowDelegate

# Commands the panel may run without an approval round-trip, mirroring the
# web server's allowlist. Everything else is refused in the UI.
ALLOWED_BINARIES = {"npm", "npx", "node", "python", "python3", "pytest", "git", "ls", "wc"}
FORBIDDEN_CHARS = set(";|&><`$(){}[]\\\n\r")

PRESETS: list[tuple[str, str]] = [
    ("TypeScript", "npx tsc --noEmit"),
    ("Lint", "npm run lint"),
    ("Build", "npm run build"),
    ("Python Tests", "python -m pytest -q"),
    ("Git Status", "git status --short"),
    ("Git Diff Stat", "git diff --stat"),
]


class _CheckWorker(QThread):
    """Runs one allowlisted command off the GUI thread."""

    finished_with_result = Signal(str, int, float, str)  # command, exit code, seconds, output

    def __init__(self, command: str, cwd: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._command = command
        self._cwd = cwd

    def run(self) -> None:  # noqa: D102 (QThread API)
        started = time.monotonic()
        try:
            argv = shlex.split(self._command, posix=os.name != "nt")
            if os.name == "nt":
                argv = [
                    tok[1:-1]
                    if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ("\"", "'")
                    else tok
                    for tok in argv
                ]
            proc = subprocess.run(
                argv,
                cwd=self._cwd or None,
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            output = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
            code = proc.returncode
        except FileNotFoundError:
            output, code = f"Command not found: {self._command}", -1
        except subprocess.TimeoutExpired:
            output, code = f"Command timed out after 120s: {self._command}", -1
        except ValueError as exc:
            output, code = f"Could not run command: {exc}", -1
        elapsed = time.monotonic() - started
        self.finished_with_result.emit(self._command, code, elapsed, output)


class ChecksPanel(QWidget):
    """Verification presets + allowlisted command runner + diagnostics."""

    file_open_requested = Signal(str, int)
    fix_requested = Signal(str)  # formatted diagnostics text for the agent
    check_finished = Signal(str, int, float)  # command, exit code, seconds

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cwd = ""
        self._tokens: dict = DEFAULT_TOKENS
        self._worker: _CheckWorker | None = None
        self._last_diagnostics: list[Diagnostic] = []
        self._build_ui()

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header_bar = QWidget()
        header_bar.setObjectName("panelToolbar")
        header = QHBoxLayout(header_bar)
        header.setContentsMargins(10, 6, 10, 6)
        header.setSpacing(6)
        header.addWidget(SectionHeader("Checks"))
        self.status_label = QLabel("Run a verification preset or a command")
        self.status_label.setObjectName("mutedLabel")
        header.addWidget(self.status_label)
        header.addStretch()
        self.fix_btn = QPushButton("Fix with AI")
        self.fix_btn.setObjectName("compactButton")
        self.fix_btn.setProperty("primary", True)
        self.fix_btn.setEnabled(False)
        self.fix_btn.clicked.connect(self._request_fix)
        header.addWidget(self.fix_btn)
        layout.addWidget(header_bar)

        preset_row = QWidget()
        preset_row.setObjectName("panelToolbar")
        preset_layout = QHBoxLayout(preset_row)
        preset_layout.setContentsMargins(10, 0, 10, 6)
        preset_layout.setSpacing(6)
        for label, command in PRESETS:
            btn = QPushButton(label)
            btn.setObjectName("compactButton")
            btn.setProperty("secondary", True)
            btn.setToolTip(command)
            btn.clicked.connect(lambda _=False, c=command: self.run_command(c))
            preset_layout.addWidget(btn)
        changed_btn = QPushButton("Tests (changed)")
        changed_btn.setObjectName("compactButton")
        changed_btn.setProperty("secondary", True)
        changed_btn.setToolTip("pytest on tests derived from git-changed files (full suite if none match)")
        changed_btn.clicked.connect(self._run_changed_tests)
        preset_layout.addWidget(changed_btn)
        preset_layout.addStretch()
        layout.addWidget(preset_row)

        cmd_row = QWidget()
        cmd_row.setObjectName("panelToolbar")
        cmd_layout = QHBoxLayout(cmd_row)
        cmd_layout.setContentsMargins(10, 0, 10, 6)
        cmd_layout.setSpacing(6)
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText("Allowlisted command (npm, npx, node, python, pytest, git, ls, wc)")
        self.command_input.returnPressed.connect(self._run_from_input)
        cmd_layout.addWidget(self.command_input, 1)
        run_btn = QPushButton("Run")
        run_btn.setObjectName("compactButton")
        run_btn.setProperty("primary", True)
        run_btn.clicked.connect(self._run_from_input)
        cmd_layout.addWidget(run_btn)
        layout.addWidget(cmd_row)

        self.diagnostics_tree = QTreeWidget()
        self.diagnostics_tree.setObjectName("flatTree")
        self.diagnostics_tree.setMouseTracking(True)
        self.diagnostics_tree.setItemDelegate(CompactRowDelegate(self.diagnostics_tree))
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._diagnostics_shade = ScrollEdgeShade(self.diagnostics_tree)
        self.diagnostics_tree.setHeaderHidden(True)
        self.diagnostics_tree.setColumnCount(1)
        self.diagnostics_tree.itemDoubleClicked.connect(self._open_diagnostic)
        layout.addWidget(self.diagnostics_tree, 2)
        self.empty_state = DepthEmptyState(
            "check",
            "No diagnostics yet",
            "Run a verification preset or command to see parsed diagnostics here.",
            parent=self.diagnostics_tree.viewport(),
        )
        self.diagnostics_tree.viewport().installEventFilter(self)
        self._sync_empty_state()

        self.result_view = QPlainTextEdit()
        self.result_view.setReadOnly(True)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.result_view.setFont(font)
        self.result_empty = DepthEmptyState(
            "terminal",
            "No command output yet",
            "Run a verification preset or command to see its log here.",
            emblem_size=44,
        )
        self.result_empty_page = QWidget()
        empty_layout = QVBoxLayout(self.result_empty_page)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.addStretch(1)
        empty_layout.addWidget(self.result_empty, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch(1)
        self.result_view.setVisible(False)
        self.result_view.document().contentsChanged.connect(self._sync_result_empty)
        layout.addWidget(self.result_empty_page, 3)
        layout.addWidget(self.result_view, 3)

    def _sync_result_empty(self) -> None:
        has_text = bool(self.result_view.toPlainText().strip())
        self.result_view.setVisible(has_text)
        self.result_empty_page.setVisible(not has_text)

    # ------------------------------------------------------------- actions

    def set_cwd(self, path: str) -> None:
        self._cwd = path

    def _run_from_input(self) -> None:
        self.run_command(self.command_input.text().strip())

    def run_targeted_tests(self, changed_paths: list[str]) -> bool:
        """Run pytest only on tests derived from ``changed_paths`` (Phase 1)."""
        root = self._cwd or None
        return self.run_command(targeted_pytest_command(changed_paths, root))

    def _run_changed_tests(self) -> bool:
        return self.run_targeted_tests(self._changed_paths_git())

    def _changed_paths_git(self) -> list[str]:
        try:
            proc = subprocess.run(
                ["git", "-C", self._cwd or ".", "status", "--porcelain"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        paths: list[str] = []
        for line in (proc.stdout or "").splitlines():
            entry = line[3:].strip() if len(line) > 3 else ""
            if " -> " in entry:  # rename: keep the new path
                entry = entry.rsplit(" -> ", 1)[-1].strip()
            if entry:
                paths.append(entry.strip('"'))
        return paths

    def run_command(self, command: str) -> bool:
        """Run an allowlisted command; returns False if it was refused."""
        if not command:
            return False
        if any(ch in command for ch in FORBIDDEN_CHARS):
            self._set_status("Blocked: shell metacharacters are not allowed", "chip", "fail")
            return False
        try:
            argv = shlex.split(command, posix=os.name != "nt")
        except ValueError:
            self._set_status("Blocked: could not parse command", "chip", "fail")
            return False
        if not argv or argv[0] not in ALLOWED_BINARIES:
            self._set_status(
                "Blocked: only npm, npx, node, python, pytest, git, ls, wc are allowed",
                "chip",
                "fail",
            )
            return False
        if self._worker is not None and self._worker.isRunning():
            self._set_status("A check is already running", "mutedLabel")
            return False
        self.result_view.setPlainText(f"$ {command}\nRunning...")
        self._set_status(f"Running: {command}", "mutedLabel")
        self._worker = _CheckWorker(command, self._cwd)
        self._worker.finished_with_result.connect(self._on_check_finished)
        self._worker.start()
        return True

    def _on_check_finished(self, command: str, code: int, seconds: float, output: str) -> None:
        self.result_view.setPlainText(f"$ {command}\nExit code: {code} ({seconds:.2f}s)\n\n{output}")
        state = "done" if code == 0 else "fail"
        self._set_status(
            f"{command} — exit {code} ({seconds:.2f}s)",
            "chip",
            state,
        )
        self._last_diagnostics = parse_diagnostics(output)
        self.diagnostics_tree.clear()
        for d in self._last_diagnostics:
            code_part = f" {d.code}" if d.code else ""
            item = QTreeWidgetItem([f"{d.severity.upper()}{code_part}  {d.path}:{d.line}:{d.col}  {d.message}"])
            item.setData(0, 256, d.path)
            item.setData(0, 257, d.line)
            item.setToolTip(0, f"{d.path}:{d.line}:{d.col}\n{d.message}")
            self.diagnostics_tree.addTopLevelItem(item)
        if not self._last_diagnostics:
            if code == 0:
                self.diagnostics_tree.addTopLevelItem(QTreeWidgetItem(["No diagnostics parsed."]))
            else:
                self.diagnostics_tree.addTopLevelItem(
                    QTreeWidgetItem(["No diagnostics parsed from output."])
                )
        self.fix_btn.setEnabled(bool(self._last_diagnostics))
        self._sync_empty_state()
        self.check_finished.emit(command, int(code), float(seconds))

    def _sync_empty_state(self) -> None:
        if self._last_diagnostics:
            self.empty_state.hide()
            return
        self._position_empty_state()
        self.empty_state.show()
        self.empty_state.raise_()

    def _position_empty_state(self) -> None:
        viewport = self.diagnostics_tree.viewport()
        width = max(200, min(340, viewport.width() - 24))
        height = min(176, max(136, viewport.height() - 16))
        x = (viewport.width() - width) // 2
        y = max(4, (viewport.height() - height) // 2 - 10)
        self.empty_state.setGeometry(x, y, width, height)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self.diagnostics_tree.viewport() and event.type() == QEvent.Type.Resize:
            self._position_empty_state()
        return super().eventFilter(obj, event)

    def _open_diagnostic(self, item: QTreeWidgetItem, _column: int) -> None:
        path = item.data(0, 256)
        line = item.data(0, 257)
        if path:
            self.file_open_requested.emit(str(path), int(line or 1))

    def _request_fix(self) -> None:
        if self._last_diagnostics:
            self.fix_requested.emit(format_diagnostics(self._last_diagnostics))

    def _set_status(self, text: str, object_name: str, state: str = "") -> None:
        self.status_label.setText(text)
        self.status_label.setObjectName(object_name)
        if state:
            self.status_label.setProperty("state", state)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
