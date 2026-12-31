import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.terminal_panel import TerminalPanel


def test_split_terminal_creates_and_collapses_second_group(qapp) -> None:
    panel = TerminalPanel()
    first = panel._active
    assert first is not None
    assert not panel._split_visible
    assert panel.tabs_b.isHidden()

    panel.toggle_split()
    assert panel._split_visible
    assert not panel.tabs_b.isHidden()
    assert panel.tabs_b.count() == 1
    assert panel._active is panel.tabs_b.widget(0)

    panel.new_terminal()
    assert panel.tabs_b.count() == 2
    assert panel.tabs.count() == 1

    panel._close_in(panel.tabs_b, 0)
    panel._close_in(panel.tabs_b, 0)
    assert not panel._split_visible
    assert panel.tabs_b.isHidden()
    assert panel._active is first

    panel.toggle_split()
    assert panel._split_visible
    panel.toggle_split()
    assert not panel._split_visible
    assert panel.tabs_b.count() == 0
    panel.close()


def test_split_terminal_clear_only_clears_target_group(qapp) -> None:
    panel = TerminalPanel()
    a_session = panel._active
    assert a_session is not None
    a_session.output.setPlainText("left output")
    panel.toggle_split()
    b_session = panel._active
    assert b_session is not None
    b_session.output.setPlainText("right output")
    panel._clear_in(panel.tabs_b)
    assert b_session.output.toPlainText() == ""
    assert a_session.output.toPlainText() == "left output"
    panel.toggle_split()
    panel.close()
