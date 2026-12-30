"""UI-17: task discovery, test discovery, and Tasks panel."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.task_runner import discover_tasks
from aura.core.test_explorer import (
    build_pytest_task,
    discover_tests,
    failures_to_problems,
    parse_pytest_summary,
)


def _project(tmp_path: Path) -> Path:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n\n[tool.ruff]\nline-length = 100\n', encoding="utf-8"
    )
    (tmp_path / "package.json").write_text(
        json.dumps({"scripts": {"test": "vitest", "build": "vite build"}}), encoding="utf-8"
    )
    (tmp_path / "Makefile").write_text("build:\n\techo build\n\ntest: build\n\techo test\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text(
        "def test_add():\n    assert 1 + 1 == 2\n\n"
        "class TestMath:\n    def test_sub(self):\n        assert 2 - 1 == 1\n",
        encoding="utf-8",
    )
    return tmp_path


def test_discovers_tasks_from_project_files(tmp_path: Path) -> None:
    root = _project(tmp_path)
    ids = {t.id for t in discover_tasks(root)}
    assert "pytest" in ids
    assert "ruff" in ids
    assert "npm:test" in ids and "npm:build" in ids
    assert "make:build" in ids and "make:test" in ids
    kinds = {t.id: t.kind for t in discover_tasks(root)}
    assert kinds["npm:test"] == "test"
    assert kinds["npm:build"] == "build"
    assert discover_tasks(tmp_path / "missing") == []


def test_discovers_python_tests_with_lines(tmp_path: Path) -> None:
    root = _project(tmp_path)
    items = discover_tests(root)
    names = {i.name: i for i in items}
    assert "test_add" in names and "TestMath::test_sub" in names
    assert names["test_add"].path == "tests/test_calc.py"
    assert names["test_add"].line == 1
    assert names["TestMath::test_sub"].line == 5


def test_pytest_summary_parsing_and_problems(tmp_path: Path) -> None:
    output = (
        "..F\n"
        "FAILED tests/test_calc.py::test_add - AssertionError: assert 1 == 2\n"
        "1 failed, 1 passed, 1 skipped in 0.10s\n"
    )
    summary = parse_pytest_summary(output)
    assert summary["counts"] == {"passed": 1, "failed": 1, "skipped": 1, "errors": 0}
    assert summary["failures"][0]["path"] == "tests/test_calc.py"
    assert summary["failures"][0]["name"] == "test_add"
    root = _project(tmp_path)
    rows = failures_to_problems(summary["failures"], root)
    assert rows[0]["line"] == 1
    assert rows[0]["severity"] == 1
    assert rows[0]["source"] == "pytest"
    task = build_pytest_task(root)
    assert task.argv()[1:] == ["-m", "pytest", "-q"]


def test_tasks_panel_populates_from_workspace(qapp, tmp_path: Path) -> None:
    from aura.ui.widgets.tasks_panel import TasksPanel

    root = _project(tmp_path)
    panel = TasksPanel()
    panel.set_root(str(root))
    assert len(panel.tasks()) >= 4
    assert len(panel.tests()) == 2
    assert panel.tasks_list.count() == len(panel.tasks())
    assert panel.tests_tree.topLevelItemCount() == 1
    assert "task" in panel.status_label.text() and "test" in panel.status_label.text()


def test_task_and_test_rows_paint_as_glass_slabs(qapp, tmp_path: Path) -> None:
    from aura.ui.widgets.tasks_panel import TasksPanel, _TaskRowDelegate

    root = _project(tmp_path)
    panel = TasksPanel()
    panel.set_root(str(root))
    panel.resize(760, 440)
    panel.show()
    qapp.processEvents()
    try:
        assert isinstance(panel.tasks_list.itemDelegate(), _TaskRowDelegate)
        assert isinstance(panel.tests_tree.itemDelegate(), _TaskRowDelegate)
        rest = panel.tasks_list.viewport().grab().toImage()
        panel.tasks_list.setCurrentRow(0)
        qapp.processEvents()
        selected = panel.tasks_list.viewport().grab().toImage()
        assert not rest.isNull() and not selected.isNull()
        assert rest != selected
    finally:
        panel.close()


def test_tasks_panel_runs_real_pytest(qapp, tmp_path: Path) -> None:
    from aura.ui.widgets.tasks_panel import TasksPanel

    root = _project(tmp_path)
    panel = TasksPanel()
    panel.set_root(str(root))
    panel.run_all_tests()
    deadline = __import__("time").monotonic() + 30
    while panel._current_run is not None and panel._current_run.status == "running":
        if __import__("time").monotonic() > deadline:
            break
        qapp.processEvents()
        __import__("time").sleep(0.05)
    qapp.processEvents()
    assert panel._current_run is not None
    assert panel._current_run.status == "completed"
    assert "passed" in panel.status_label.text()


def test_main_window_bottom_panel_has_tasks_tab(qapp, tmp_path: Path) -> None:
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    titles = [win._panel_tabs.tabText(i) for i in range(win._panel_tabs.count())]
    assert "Tasks" in titles
    assert win._panel_tabs.widget(titles.index("Tasks")) is win.tasks_panel
    win._on_task_problems([{"path": "x.py", "line": 1, "severity": 1, "message": "boom"}])
    assert win._task_problems
    win.close()


def test_run_debug_combo_lists_project_tasks(qapp) -> None:
    from aura.ui.widgets.run_debug_panel import RunDebugPanel

    panel = RunDebugPanel()
    panel.set_task_configs(["Test: pytest", "Lint: ruff"])
    items = [panel.config_combo.itemText(i) for i in range(panel.config_combo.count())]
    assert "Task: Test: pytest" in items
    assert "Python: Current File" in items


def test_custom_tasks_file_is_discovered(tmp_path: Path) -> None:
    root = _project(tmp_path)
    (root / ".kali").mkdir()
    (root / ".kali" / "tasks.json").write_text(
        json.dumps(
            {
                "tasks": [
                    {"label": "Serve docs", "command": "python", "args": ["-m", "http.server"], "kind": "run"},
                    {"label": "", "command": "echo bad"},
                ]
            }
        ),
        encoding="utf-8",
    )
    tasks = discover_tasks(root)
    custom = [t for t in tasks if t.source == ".kali/tasks.json"]
    assert len(custom) == 1
    assert custom[0].label == "Serve docs"
    assert custom[0].args == ["-m", "http.server"]
    assert custom[0].cwd == str(root)
