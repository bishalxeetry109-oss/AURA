"""Tests for the painted 3D session-history shelf and dialog wiring."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.storage.db import SessionRecord, Storage
from aura.ui.dialogs.history_dialog import HistoryDialog
from aura.ui.qt import QTableWidgetItem
from aura.ui.theme.tokens import active_tokens, set_active_palette, tokens_for
from aura.ui.widgets.history_shelf import ROW_HEIGHT, HistoryShelfView


@pytest.fixture
def aurora_palette():
    previous = dict(active_tokens())
    set_active_palette(tokens_for("aurora"))
    yield
    set_active_palette(previous)


def _shelf(qapp, rows: int = 2, width: int = 560) -> HistoryShelfView:
    shelf = HistoryShelfView(rows, 4)
    for row in range(rows):
        shelf.setItem(row, 0, QTableWidgetItem(f"Fix login bug {row}"))
        shelf.setItem(row, 1, QTableWidgetItem("code"))
    shelf.resize(width, ROW_HEIGHT * max(1, rows) + 40)
    return shelf


def _grab(qapp, widget):
    widget.show()
    qapp.processEvents()
    image = widget.grab().toImage()
    assert not image.isNull()
    return image


def test_shelf_paints_glass_rows(qapp, aurora_palette) -> None:
    empty = _shelf(qapp, rows=0)
    populated = _shelf(qapp, rows=1)
    empty_img = _grab(qapp, empty)
    populated_img = _grab(qapp, populated)
    assert populated_img != empty_img
    empty.close()
    populated.close()


def test_hover_lifts_row_and_fires_sheen(qapp, aurora_palette) -> None:
    shelf = _shelf(qapp, rows=1)
    shelf.set_animated(False)
    idle = _grab(qapp, shelf)
    shelf.set_hover_row(0)
    assert shelf.hovered_row() == 0
    qapp.processEvents()
    hovered = shelf.grab().toImage()
    assert hovered != idle
    shelf.set_hover_row(-1)
    assert shelf.hovered_row() == -1
    shelf.close()


def test_selection_changes_row_material(qapp, aurora_palette) -> None:
    shelf = _shelf(qapp, rows=1)
    shelf.set_animated(False)
    idle = _grab(qapp, shelf)
    shelf.selectRow(0)
    qapp.processEvents()
    selected = shelf.grab().toImage()
    assert selected != idle
    shelf.close()


def test_animation_toggle_freezes_all_motion(qapp, aurora_palette) -> None:
    shelf = _shelf(qapp, rows=1)
    shelf.set_animated(False)
    assert shelf.is_animated() is False
    shelf.set_hover_row(0)
    assert shelf._hover_anim.state().name != "Running"
    assert shelf._sheen_anim.state().name != "Running"
    shelf.pulse()
    assert shelf._pulse is None
    shelf.set_animated(True)
    shelf.pulse()
    assert shelf._pulse is not None or shelf._pulse_anim.state().name == "Running"
    shelf.close()


def test_shelf_follows_theme_palette(qapp) -> None:
    previous = dict(active_tokens())
    try:
        set_active_palette(tokens_for("aurora"))
        dark = _shelf(qapp, rows=1)
        dark.set_animated(False)
        dark_img = _grab(qapp, dark)
        set_active_palette(tokens_for("solar"))
        dark.deleteLater()
        light = _shelf(qapp, rows=1)
        light.set_animated(False)
        light_img = _grab(qapp, light)
        assert dark_img != light_img
        light.close()
    finally:
        set_active_palette(previous)


def test_history_dialog_hosts_shelf_and_stat_pills(qapp, tmp_path: Path, aurora_palette) -> None:
    storage = Storage(tmp_path / "state.db")
    for sid, pinned, archived in (("s1", True, False), ("s2", False, False), ("s3", False, True)):
        storage.save_session(
            SessionRecord(
                id=sid,
                workspace_root=str(tmp_path),
                mode="code",
                title=f"Session {sid}",
                pinned=pinned,
                archived=archived,
                messages=[
                    {"role": "user", "content": "Fix the login bug"},
                    {"role": "assistant", "content": "Patched."},
                ],
            )
        )
    dialog = HistoryDialog(storage, str(tmp_path))
    assert isinstance(dialog.table, HistoryShelfView)
    assert dialog.table.rowCount() == 2
    assert dialog.shown_pill._value == "2"
    assert dialog.pinned_pill._value == "1"
    assert dialog.archived_pill._value == "0"

    dialog.show_archived.setChecked(True)
    assert dialog.table.rowCount() == 3
    assert dialog.shown_pill._value == "3"
    assert dialog.archived_pill._value == "1"

    dialog.filter.setText("Session s1")
    assert dialog.table.rowCount() == 1
    assert dialog.shown_pill._value == "1"
    dialog.close()


def test_flash_row_lifts_and_settles(qapp, aurora_palette) -> None:
    shelf = _shelf(qapp, rows=2)
    shelf.set_animated(False)
    plain = _grab(qapp, shelf)
    shelf.set_animated(True)
    shelf.flash_row(1)
    assert shelf.flashed_row() == 1
    shelf._flash_anim.stop()
    shelf._on_flash_value(0.12)
    qapp.processEvents()
    lifted = shelf.grab().toImage()
    assert lifted != plain
    shelf._clear_flash()
    assert shelf.flashed_row() == -1
    shelf.close()


def test_flash_row_is_static_under_reduced_motion(qapp, aurora_palette) -> None:
    shelf = _shelf(qapp, rows=1)
    shelf.set_animated(False)
    shelf.flash_row(0)
    assert shelf.flashed_row() == 0
    assert shelf._flash is None
    shelf.set_animated(False)
    assert shelf.flashed_row() == -1
    shelf.close()


def test_pin_moves_row_to_top_and_flashes_it(qapp, tmp_path: Path, aurora_palette) -> None:
    storage = Storage(tmp_path / "state.db")
    for sid, updated in (("a", 1000.0), ("b", 900.0), ("c", 800.0)):
        storage.save_session(
            SessionRecord(
                id=sid,
                workspace_root=str(tmp_path),
                mode="code",
                title=f"Session {sid}",
                updated_at=updated,
                messages=[
                    {"role": "user", "content": "Fix the login bug"},
                    {"role": "assistant", "content": "Patched."},
                ],
            )
        )
    dialog = HistoryDialog(storage, str(tmp_path))
    try:
        assert dialog.table.rowCount() == 3
        target_id = dialog.table.item(1, 0).data(256)
        dialog.table.selectRow(1)
        dialog.pin_btn.click()
        qapp.processEvents()
        assert dialog.table.item(0, 0).data(256) == target_id
        assert dialog.table.flashed_row() == 0
        assert dialog.pinned_pill._value == "1"
    finally:
        dialog.close()
