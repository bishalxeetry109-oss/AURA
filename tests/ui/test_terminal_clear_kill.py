"""Terminal Clear / Kill commands are reachable from menu and palette."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_clear_and_kill_commands(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    session = win.terminal._active
    assert session is not None
    session.output.setPlainText("output line")

    palette = win._build_command_palette()
    by_id = {cid: cb for cid, _label, cb, _icon in palette._commands}
    assert set(by_id) >= {"clear_terminal", "kill_terminal"}

    by_id["clear_terminal"]()
    qapp.processEvents()
    assert session.output.toPlainText() == ""

    killed: list[int] = []
    session.kill_process = lambda: killed.append(1)
    by_id["kill_terminal"]()
    assert killed == [1]
    win.close()
