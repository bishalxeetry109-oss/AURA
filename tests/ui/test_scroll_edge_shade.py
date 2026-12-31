"""Scroll edge shading: content fades into the room at scroll edges."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QLabel, QScrollArea, Qt, QVBoxLayout, QWidget
from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade


def _shade_energy(image) -> int:
    return sum(
        image.pixelColor(x, y).alpha()
        for y in range(0, image.height(), 2)
        for x in range(0, image.width(), 2)
    )


def _scroll_area(qapp, rows: int = 30) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    body = QWidget()
    layout = QVBoxLayout(body)
    for i in range(rows):
        layout.addWidget(QLabel(f"row {i}"))
    layout.addStretch(1)
    area.setWidget(body)
    area.resize(300, 180)
    area.show()
    qapp.processEvents()
    return area


def test_scroll_edge_shade_paints_only_where_content_overflows(qapp) -> None:
    area = _scroll_area(qapp)
    shade = ScrollEdgeShade(area)
    qapp.processEvents()
    assert shade.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    bar = area.verticalScrollBar()
    bar.setValue(bar.minimum())
    qapp.processEvents()
    assert _shade_energy(shade.grab().toImage()) > 0
    bar.setValue(bar.maximum())
    qapp.processEvents()
    assert _shade_energy(shade.grab().toImage()) > 0
    area.close()


def test_scroll_edge_shade_attaches_to_tree_views(qapp) -> None:
    from aura.ui.qt import QStandardItem, QStandardItemModel, QTreeView

    tree = QTreeView()
    model = QStandardItemModel(tree)
    for i in range(40):
        model.appendRow(QStandardItem(f"item {i}"))
    tree.setModel(model)
    tree.resize(240, 140)
    tree.show()
    qapp.processEvents()
    shade = ScrollEdgeShade(tree)
    qapp.processEvents()
    assert _shade_energy(shade.grab().toImage()) > 0
    tree.close()


def test_scroll_edge_shade_paints_horizontal_overflow(qapp) -> None:
    area = QScrollArea()
    area.setWidgetResizable(True)
    body = QWidget()
    body.setMinimumWidth(900)
    area.setWidget(body)
    area.resize(220, 120)
    area.show()
    qapp.processEvents()
    shade = ScrollEdgeShade(area, axis="horizontal")
    qapp.processEvents()
    assert _shade_energy(shade.grab().toImage()) > 0
    area.close()


def test_scroll_edge_shade_skips_short_content(qapp) -> None:
    area = _scroll_area(qapp, rows=2)
    shade = ScrollEdgeShade(area)
    qapp.processEvents()
    if area.verticalScrollBar().maximum() == 0:
        assert _shade_energy(shade.grab().toImage()) == 0
    area.close()
