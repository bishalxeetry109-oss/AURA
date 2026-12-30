"""About KALI: framed around the prism-K mark."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura import __version__
from aura.branding import APP_DISPLAY_NAME, APP_TAGLINE
from aura.ui.widgets.about_dialog import AboutDialog
from aura.ui.widgets.brand_mark import CrystalMark


def _dialog() -> AboutDialog:
    dialog = AboutDialog()
    dialog.mark.set_animated(False)
    return dialog


def test_about_dialog_carries_the_brand_mark_and_copy(qapp) -> None:
    dialog = _dialog()
    try:
        dialog.show()
        qapp.processEvents()
        assert isinstance(dialog.mark, CrystalMark)
        assert dialog.title_label.text() == APP_DISPLAY_NAME
        assert dialog.tagline_label.text() == APP_TAGLINE
        assert f"v{__version__}" in dialog.version_label.text()
        assert "local-first" in dialog.description_label.text().lower()
        assert not dialog.grab().toImage().isNull()
    finally:
        dialog.close()


def test_about_dialog_is_frameless_and_centres_on_its_parent(qapp) -> None:
    from aura.ui.qt import Qt

    dialog = _dialog()
    try:
        dialog.show()
        qapp.processEvents()
        assert dialog.windowTitle() == f"About {APP_DISPLAY_NAME}"
        assert dialog.windowFlags() & Qt.WindowType.FramelessWindowHint
        assert dialog.close_button.text() == "Close"
        assert dialog.close_button.isDefault()
        dialog.close_button.click()
        qapp.processEvents()
        assert dialog.result() == dialog.DialogCode.Accepted
    finally:
        dialog.close()


def test_command_palette_lists_the_about_command(qapp, app_state, monkeypatch) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets import about_dialog as about_module

    opened: dict[str, str] = {}

    def fake_exec(self) -> int:
        opened["title"] = self.windowTitle()
        return 0

    monkeypatch.setattr(about_module.AboutDialog, "exec", fake_exec)
    win = MainWindow(app_state)
    try:
        palette = win._build_command_palette()
        commands = {cid: (label, callback) for cid, label, callback, _icon in palette._commands}
        assert "about" in commands
        label, callback = commands["about"]
        assert label == "Help: About KALI"
        callback()
        assert opened.get("title") == f"About {APP_DISPLAY_NAME}"
    finally:
        win.close()


def test_brand_mark_click_opens_about(qapp, app_state, monkeypatch) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets import about_dialog as about_module

    opened: dict[str, str] = {}

    def fake_exec(self) -> int:
        opened["title"] = self.windowTitle()
        return 0

    monkeypatch.setattr(about_module.AboutDialog, "exec", fake_exec)
    win = MainWindow(app_state)
    try:
        win.brand_logo.clicked.emit()
        assert opened.get("title") == f"About {APP_DISPLAY_NAME}"
    finally:
        win.close()


def test_show_about_opens_the_branded_dialog(qapp, app_state, monkeypatch) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets import about_dialog as about_module

    opened: dict[str, str] = {}

    def fake_exec(self) -> int:
        opened["title"] = self.windowTitle()
        return 0

    monkeypatch.setattr(about_module.AboutDialog, "exec", fake_exec)
    win = MainWindow(app_state)
    try:
        win.show_about()
        assert opened.get("title") == f"About {APP_DISPLAY_NAME}"
    finally:
        win.close()
