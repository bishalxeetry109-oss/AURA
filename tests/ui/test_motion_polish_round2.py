"""Second motion/design polish pass: sheen, tilt, palette tint + count, motion toggles."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import Qt
from aura.ui.theme.tokens import tokens_for
from aura.ui.widgets.command_palette import CommandPalette, _MatchLabel
from aura.ui.widgets.welcome_hero import GlassCard, RecentChip


def test_match_label_tints_matches_but_keeps_plain_text(qapp) -> None:
    label = _MatchLabel("Edit: Format Selection")
    label.set_match("format")
    assert label.text() == "Edit: Format Selection"
    assert label.textFormat() == Qt.TextFormat.RichText
    label.set_match("zzz")
    assert label.text() == "Edit: Format Selection"


def test_command_palette_reports_result_count(qapp) -> None:
    palette = CommandPalette()
    palette.add_command("a", "Edit: Format Selection", lambda: None, "edit")
    palette.add_command("b", "View: Toggle Zen Mode", lambda: None, "expand")
    palette.input.setText("format")
    palette._filter()
    assert palette.count_label.text() == "1 result"
    palette.input.setText("")
    palette._filter()
    assert palette.count_label.text() == "2 results"
    palette.reject()


def test_glass_card_sheen_and_tilt_change_the_render(qapp) -> None:
    card = GlassCard("sparkles", "New File", "Create an untitled file", "Ctrl+N", tokens_for("aurora"))
    card.resize(320, 84)
    plain = card.grab().toImage()
    card._hover = 1.0
    card._sheen = 0.45
    card._tilt = (0.8, 0.8)
    swept = card.grab().toImage()
    assert plain != swept
    assert card._sheen_anim.duration() > 0
    assert card._hover_anim.duration() > 0


def test_recent_chip_exposes_eased_hover_state(qapp, tmp_path) -> None:
    target = tmp_path / "demo.py"
    target.write_text("print('hi')\n", encoding="utf-8")
    chip = RecentChip(str(target), tokens_for("aurora"))
    chip.resize(200, 30)
    idle = chip.grab().toImage()
    chip._hover = 1.0
    chip._sheen = 0.5
    hovered = chip.grab().toImage()
    assert idle != hovered
    assert chip._hover_anim.duration() > 0


def test_command_palette_lists_and_opens_recent_files(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    target = tmp_path / "notes.py"
    target.write_text("x = 1\n", encoding="utf-8")
    app_state.config_service.config.recent_files = [str(target)]
    app_state.config_service.config.recent_workspaces = [str(tmp_path)]
    win = MainWindow(app_state)
    palette = win._build_command_palette()
    entries = [
        command
        for command in palette._commands
        if command[1].startswith("File: Open Recent \u2014")
    ]
    assert [entry[1] for entry in entries] == ["File: Open Recent \u2014 notes.py"]
    folder_entries = [
        command
        for command in palette._commands
        if command[1].startswith("File: Open Recent Folder")
    ]
    assert folder_entries and folder_entries[0][1].endswith(tmp_path.name)
    entries[0][2]()
    qapp.processEvents()
    assert win.editor_tabs.count() == 1
    win.close()


def test_palette_motion_toggles_and_zen_pulse(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()

    win._toggle_reduced_motion()
    assert app_state.config_service.config.reduce_motion is True
    assert win._motion_ok is False
    win._toggle_reduced_motion()
    assert app_state.config_service.config.reduce_motion is False
    assert win._motion_ok is True

    win._toggle_ambient_background()
    assert app_state.config_service.config.ambient_background is False
    assert win._ambient_enabled is False
    win._toggle_ambient_background()
    assert app_state.config_service.config.ambient_background is True
    assert win._ambient_enabled is True

    win._toggle_zen_mode()
    assert win._zen_mode is True
    assert hasattr(win, "_theme_fade")
    win._toggle_zen_mode()
    assert win._zen_mode is False
    win.close()
