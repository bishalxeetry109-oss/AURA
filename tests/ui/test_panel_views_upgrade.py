"""Regression coverage for the secondary bottom-panel views upgrade."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.debug_console import DebugConsole


def test_debug_console_has_a_prompt_row(qapp) -> None:
    console = DebugConsole()
    try:
        assert console.input_row.objectName() == "debugConsoleInputRow"
        assert console.prompt_label.objectName() == "debugConsolePrompt"
        assert console.input.parentWidget() is console.input_row
        assert console.input.objectName() == "debugConsoleInput"
        console.log("> value")
        assert "value" in console.output.toPlainText()
    finally:
        console.close()


def test_panel_views_qss_ships_last_and_balanced() -> None:
    for theme in sorted(PALETTES):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        assert "Workbench panel views" in qss
        for marker in (
            "QTreeWidget#portsTree",
            "QTreeWidget#testsTree",
            "QListWidget#tasksList",
            "QPlainTextEdit#tasksOutput",
            "QPlainTextEdit#gitDetailsBody",
            "QPlainTextEdit#debugConsoleOutput",
            "QFrame#debugConsoleInputRow",
            "QComboBox#tasksHistoryCombo",
        ):
            assert marker in qss, marker
        if "Review surface" in qss:
            assert qss.index("Workbench panel views") > qss.index("Review surface")


def test_ports_and_tasks_panels_keep_their_trees(qapp) -> None:
    from aura.ui.widgets.ports_panel import PortsPanel
    from aura.ui.widgets.tasks_panel import TasksPanel

    ports = PortsPanel()
    assert ports.tree.objectName() == "portsTree"
    ports.close()

    tasks = TasksPanel()
    assert tasks.tasks_list.objectName() == "tasksList"
    assert tasks.tests_tree.objectName() == "testsTree"
    assert tasks.output.objectName() == "tasksOutput"
    tasks.close()


def test_hunk_stage_dialog_uses_cards_and_a_header(qapp) -> None:
    from aura.ui.qt import QFrame
    from aura.ui.widgets.git_panel import _HunkStageDialog

    diff = "@@ -1 +1 @@\n-old\n+new\n@@ -10 +10 @@\n-a\n+b\n"
    dialog = _HunkStageDialog("src/main.py", diff, False)
    try:
        assert dialog.objectName() == "hunkDialog"
        assert dialog.findChild(QFrame, "hunkDialogHeader") is not None
        rows = dialog.findChildren(QFrame, "hunkRow")
        assert len(rows) == 2
        assert len(dialog._checks) == 2
        for check in dialog._checks:
            assert check.text() == ""
            assert check.accessibleName().startswith("@@")
            assert check.isChecked()
    finally:
        dialog.close()
