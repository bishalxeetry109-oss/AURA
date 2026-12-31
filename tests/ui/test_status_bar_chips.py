"""Status bar chips collapse instead of drawing an empty pill."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_empty_status_chips_stay_collapsed(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.resize(1500, 900)
    win.show()
    qapp.processEvents()
    try:
        # Background startup work may briefly set a status; isolate the empty rule.
        win._set_agent_status("")
        qapp.processEvents()
        assert not win.agent_label.isVisible()
        assert not win.blame_label.isVisible()
    finally:
        win.close()


def test_agent_chip_appears_only_with_text(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.resize(1500, 900)
    win.show()
    qapp.processEvents()
    try:
        win._set_agent_status("Planning edits")
        assert win.agent_label.isVisible()
        win._set_agent_status("")
        assert not win.agent_label.isVisible()
    finally:
        win.close()


def test_chip_content_probe_accepts_text_and_rejects_blanks(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    try:
        assert MainWindow._status_chip_has_content(win.model_label)
        assert not MainWindow._status_chip_has_content(win.blame_label)
    finally:
        win.close()


def test_status_chip_paints_a_hover_sheen(qapp) -> None:
    from aura.ui.widgets.main_window_status import _StatusSheenButton

    button = _StatusSheenButton()
    button.setText("Ln 1, Col 1")
    button.setFixedSize(120, 24)
    button.show()
    qapp.processEvents()
    try:
        rest = button.grab().toImage()
        button._sheen = 0.5  # noqa: SLF001
        button.update()
        qapp.processEvents()
        sheen = button.grab().toImage()
        assert not rest.isNull() and not sheen.isNull()
        assert rest != sheen
    finally:
        button.close()


def test_status_bar_chrome_is_clean(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    try:
        assert win.statusBar().isSizeGripEnabled() is False
        text = win._model_status_text()
        assert ":no model" not in text
        assert "·" in text or ":" not in text
    finally:
        win.close()
