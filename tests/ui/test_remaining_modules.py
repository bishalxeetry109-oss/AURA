"""Direct tests for debug session, icons and the AI assistant service."""
from __future__ import annotations

import json

try:
    import PySide6  # noqa: F401
except Exception:
    import pytest

    pytest.skip("No Qt binding available", allow_module_level=True)


def test_debug_session_dispatches_sentinel_events(qapp):
    from aura.ui.debug_session import SENTINEL, PythonDebugSession

    session = PythonDebugSession()
    output: list[str] = []
    stopped: list[dict] = []
    evaluated: list[dict] = []
    finished: list[int] = []
    session.output.connect(output.append)
    session.stopped.connect(stopped.append)
    session.evaluated.connect(evaluated.append)
    session.finished.connect(finished.append)

    session._handle_line("plain output")
    assert output == ["plain output"]

    session._handle_line("prelude" + SENTINEL + json.dumps({"event": "stopped", "line": 4}))
    assert session.is_paused() is True
    assert stopped and stopped[0]["line"] == 4

    session._handle_line(SENTINEL + json.dumps({"event": "evaluated", "value": "42"}))
    assert evaluated and evaluated[0]["value"] == "42"

    session._handle_line(SENTINEL + json.dumps({"event": "finished", "exit": 3}))
    session._handle_line(SENTINEL + json.dumps({"event": "finished", "exit": 4}))
    assert finished == [3]
    assert session.is_paused() is False
    session.deleteLater()


def test_file_and_folder_icons_render_and_cache(qapp):
    from aura.ui.widgets.file_icons import file_icon, folder_icon, ui_icon

    assert not folder_icon().isNull()
    assert not folder_icon(expanded=True).isNull()
    icon = file_icon("src/app.py")
    assert not icon.isNull()
    assert file_icon("src/app.py") is icon
    assert not file_icon("README.md").isNull()
    assert not file_icon(".env.local").isNull()
    assert not ui_icon("new_file").isNull()
    assert ui_icon("definitely-not-an-icon").isNull()


