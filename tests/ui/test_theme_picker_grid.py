"""Theme swatch grid wraps without leaving a lone tile on the last row."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import Qt
from aura.ui.widgets.theme_picker import ThemePicker


def _row_counts(picker: ThemePicker) -> dict[int, int]:
    counts: dict[int, int] = {}
    for index in range(len(picker._swatches)):
        row = index // max(picker._columns, 1)
        counts[row] = counts.get(row, 0) + 1
    return counts


def test_grid_rebalances_instead_of_leaving_one_orphan_tile(qapp) -> None:
    picker = ThemePicker("dark")
    picker.resize(940, 160)
    picker.show()
    qapp.processEvents()
    try:
        counts = _row_counts(picker)
        if len(counts) > 1:
            assert min(counts.values()) >= 2, counts
    finally:
        picker.close()


def test_narrow_grid_collapses_to_a_single_column(qapp) -> None:
    picker = ThemePicker("dark")
    picker.resize(80, 600)
    picker.show()
    qapp.processEvents()
    try:
        assert picker._columns == 1
    finally:
        picker.close()


def test_arrow_keys_move_across_rows(qapp) -> None:
    from aura.ui.qt import QEvent, QKeyEvent

    picker = ThemePicker("dark")
    picker.resize(940, 160)
    picker.show()
    qapp.processEvents()
    try:
        keys = list(picker._swatches)
        columns = picker._columns
        first = picker.swatch(keys[0])
        assert first is not None
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier)
        first.keyPressEvent(event)
        qapp.processEvents()
        assert picker.current() == keys[min(columns, len(keys) - 1)]
    finally:
        picker.close()
