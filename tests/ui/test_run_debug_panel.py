import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    try:
        import PyQt6  # noqa: F401
    except Exception:
        pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QWidget
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.explorer_panel import ExplorerPanel
from aura.ui.widgets.run_debug_panel import RunDebugPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_debug_panel_controls_and_running_state(qapp):
    from aura.ui.widgets.sidebar_3d import CompactRowDelegate

    panel = RunDebugPanel()
    assert isinstance(panel.breakpoints_list.itemDelegate(), CompactRowDelegate)
    assert isinstance(panel.watch_list.itemDelegate(), CompactRowDelegate)
    assert panel.config_combo.count() >= 1
    assert panel.start_button.isEnabled()
    assert not panel.stop_button.isEnabled()
    starts = []
    stops = []
    panel.start_requested.connect(starts.append)
    panel.stop_requested.connect(lambda: stops.append(True))
    panel.start_button.click()
    panel.set_running(True, "Running app.py")
    assert starts == [panel.config_combo.currentText()]
    assert panel.is_running()
    assert not panel.start_button.isEnabled()
    assert panel.stop_button.isEnabled()
    assert "Running" in panel.status_label.text()
    panel.stop_button.click()
    assert stops == [True]
    panel.set_running(False)
    assert panel.start_button.isEnabled()
    assert not panel.stop_button.isEnabled()
    panel.close()


def test_debug_panel_breakpoints(qapp):
    panel = RunDebugPanel()
    assert panel.breakpoints_list.item(0).text() == "No breakpoints"
    panel.set_breakpoint("/tmp/app.py", 7)
    panel.set_breakpoint("/tmp/app.py", 3)
    panel.set_breakpoint("/tmp/lib.py", 10)
    assert panel.breakpoints() == {"/tmp/app.py": [3, 7], "/tmp/lib.py": [10]}
    assert panel.lines_for("/tmp/app.py") == [3, 7]
    assert panel.breakpoints_list.count() == 3
    removed = []
    panel.breakpoint_removed.connect(lambda path, line: removed.append((path, line)))
    item = panel.breakpoints_list.item(0)
    panel._on_breakpoint_double_clicked(item)
    assert panel.breakpoints()["/tmp/app.py"] == [7]
    assert len(removed) == 1 and removed[0][1] == 3
    panel.set_breakpoint("/tmp/app.py", 7, False)
    assert "/tmp/app.py" not in panel.breakpoints()
    panel.clear_breakpoints()
    assert panel.breakpoints() == {}
    panel.close()


def test_debug_panel_restart_and_call_stack_navigation(qapp):
    panel = RunDebugPanel()
    restarts = []
    frames = []
    panel.restart_requested.connect(lambda: restarts.append(True))
    panel.frame_activated.connect(lambda path, line: frames.append((path, line)))
    assert not panel.restart_button.isEnabled()
    panel.set_running(True, "Debugging app.py")
    assert panel.restart_button.isEnabled()
    panel.restart_button.click()
    assert restarts == [True]
    changes = []
    panel.pause_on_exceptions_changed.connect(changes.append)
    panel.pause_on_exceptions_button.click()
    assert changes == [True]
    assert panel.pause_on_exceptions() is True
    panel.set_paused(
        {
            "reason": "breakpoint",
            "variables": {"total": "5"},
            "frames": [
                {"file": "/tmp/app.py", "line": 12, "name": "add"},
                {"file": "/tmp/lib.py", "line": 4, "name": "main"},
            ],
        }
    )
    assert panel.call_stack_list.count() == 2
    panel._on_call_stack_clicked(panel.call_stack_list.item(1))
    assert frames == [("/tmp/lib.py", 4)]
    panel.close()


def test_debug_panel_disable_enable_and_clear_breakpoints(qapp):
    panel = RunDebugPanel()
    panel.set_breakpoint("/tmp/app.py", 3)
    panel.set_breakpoint("/tmp/app.py", 7)
    events = []
    panel.breakpoint_enabled_changed.connect(
        lambda path, line, enabled: events.append((path, line, enabled))
    )
    panel.set_breakpoint_enabled("/tmp/app.py", 3, False)
    assert panel.is_breakpoint_enabled("/tmp/app.py", 3) is False
    assert panel.enabled_lines_for("/tmp/app.py") == [7]
    assert list(panel.breakpoints_payload()["/tmp/app.py"]) == [
        {"line": 7, "condition": ""}
    ]
    assert "(disabled)" in panel.breakpoints_list.item(0).text()
    assert events == [("/tmp/app.py", 3, False)]
    panel.set_breakpoint_enabled("/tmp/app.py", 3, True)
    assert panel.enabled_lines_for("/tmp/app.py") == [3, 7]
    panel.clear_breakpoints()
    assert panel.breakpoints_payload() == {}
    panel.close()


def test_debug_sections_collapse(qapp):
    panel = RunDebugPanel()
    assert panel.watch_section.body.isHidden()
    panel.watch_section.header_button.click()
    assert not panel.watch_section.body.isHidden()
    panel.watch_section.header_button.click()
    assert panel.watch_section.body.isHidden()
    panel.close()


def test_explorer_hosts_debug_view(qapp):
    panel = ExplorerPanel(QWidget(), QWidget(), QWidget(), debug=RunDebugPanel())
    panel.switch_tab("debug")
    assert panel.current_tab() == "debug"
    assert panel.section_body("debug") is not None
    panel.switch_tab("files")
    assert panel.current_tab() == "files"
    panel.close()


def test_editor_breakpoints_toggle_and_signal(qapp):
    editor = CodeEditor(None, engine="native")
    toggles = []
    editor.breakpoint_toggled.connect(lambda path, line, enabled: toggles.append((path, line, enabled)))
    editor.set_breakpoints([2, 4])
    assert editor.breakpoint_lines() == [2, 4]
    assert editor.toggle_breakpoint(4) is False
    assert editor.breakpoint_lines() == [2]
    assert editor.toggle_breakpoint(6) is True
    assert editor.breakpoint_lines() == [2, 6]
    assert toggles == [("", 4, False), ("", 6, True)]
    editor.close()
