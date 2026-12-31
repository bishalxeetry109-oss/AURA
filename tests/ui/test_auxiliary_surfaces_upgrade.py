"""Regression coverage for the auxiliary editor surfaces upgrade."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import build_qss


def test_version_diff_dialog_has_header_card_and_fills_height(qapp) -> None:
    from aura.ui.qt import QFrame
    from aura.ui.widgets.timeline_view import VersionDiffDialog

    dialog = VersionDiffDialog(
        None,
        path="src/main.py",
        title="src/main.py \u2014 2 days ago",
        old_label="2 days ago",
        old_text="a = 1\n",
        new_label="Now",
        new_text="a = 2\n",
        can_restore=True,
    )
    try:
        assert dialog.objectName() == "timelineDiffDialog"
        assert dialog.findChild(QFrame, "timelineDiffHeader") is not None
        from aura.ui.qt import QTextEdit

        diff = dialog.findChild(QTextEdit, "timelineDiffView")
        assert diff is not None
        assert diff.maximumHeight() > 1000
    finally:
        dialog.close()


def test_auxiliary_surfaces_qss_ships_last_and_balanced() -> None:
    for theme in sorted(PALETTES):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        assert "Auxiliary surfaces" in qss
        for marker in (
            "QDialog#timelineDiffDialog",
            "QFrame#timelineDiffHeader",
            "QWidget#terminalFindBar",
            "QLineEdit#terminalFindInput",
            "QTextBrowser#markdownPreview",
            "QWidget#keybindingsCaptureRow",
        ):
            assert marker in qss, marker
        if "Notification surface" in qss:
            assert qss.index("Auxiliary surfaces") > qss.index("Notification surface")


def test_keybindings_dialog_has_a_titled_header(qapp) -> None:
    from aura.ui.qt import QFrame
    from aura.ui.widgets.keybindings_editor import KeybindingsDialog

    dialog = KeybindingsDialog(
        [
            ("file.new", "File: New File", "Ctrl+N"),
            ("palette.show", "View: Command Palette", "Ctrl+Shift+P"),
        ]
    )
    try:
        assert dialog.findChild(QFrame, "keybindingsHeader") is not None
        assert "commands" in dialog.subtitle.text()
        assert dialog.subtitle.text().startswith("2 ")
    finally:
        dialog.close()
