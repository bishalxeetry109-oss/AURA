"""Ports panel: read-only list of listening TCP ports (Stage UI-07).

Data comes from the OS port table via ``aura.core.port_scanner``; refresh is
explicit and nothing is killed or started from here.
"""
from __future__ import annotations

from aura.core.port_scanner import PortInfo, list_listening_ports
from aura.ui.qt import (
    QEvent,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.sidebar_3d import CompactRowDelegate


class PortsPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("portsPanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QWidget(self)
        bar.setObjectName("panelToolbar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(8)
        self.status_label = QLabel("Listening ports", bar)
        self.status_label.setObjectName("kali-text-muted")
        row.addWidget(self.status_label, 1)
        self.refresh_button = QPushButton("Refresh", bar)
        self.refresh_button.setObjectName("compactButton")
        self.refresh_button.setProperty("secondary", True)
        self.refresh_button.clicked.connect(self.refresh)
        row.addWidget(self.refresh_button)
        layout.addWidget(bar)

        self.tree = QTreeWidget(self)
        self.tree.setObjectName("portsTree")
        self.tree.setMouseTracking(True)
        self.tree.setItemDelegate(CompactRowDelegate(self.tree))
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Port", "Process", "Address", "PID"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(False)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.tree, 1)
        self.empty_state = DepthEmptyState(
            "activity",
            "No listening ports",
            "Ports opened by running servers and tools will appear here.",
            parent=self.tree.viewport(),
        )
        self.tree.viewport().installEventFilter(self)
        self._sync_empty_state()

    def _sync_empty_state(self) -> None:
        if self.tree.topLevelItemCount() > 0:
            self.empty_state.hide()
            return
        self._position_empty_state()
        self.empty_state.show()
        self.empty_state.raise_()

    def _position_empty_state(self) -> None:
        viewport = self.tree.viewport()
        width = max(200, min(340, viewport.width() - 24))
        height = min(176, max(136, viewport.height() - 16))
        x = (viewport.width() - width) // 2
        y = max(4, (viewport.height() - height) // 2 - 10)
        self.empty_state.setGeometry(x, y, width, height)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self.tree.viewport() and event.type() == QEvent.Type.Resize:
            self._position_empty_state()
        return super().eventFilter(obj, event)

    def set_ports(self, ports: list[PortInfo]) -> None:
        self.tree.clear()
        for info in sorted(ports, key=lambda p: p.port):
            item = QTreeWidgetItem(
                [
                    str(info.port),
                    info.process or "—",
                    info.address or "*",
                    str(info.pid) if info.pid else "—",
                ]
            )
            item.setToolTip(0, f"{info.protocol}://{info.address}:{info.port}")
            self.tree.addTopLevelItem(item)
        self.status_label.setText(
            f"{len(ports)} listening port{'s' if len(ports) != 1 else ''}"
            if ports
            else "No listening ports detected"
        )
        self._sync_empty_state()

    def refresh(self) -> None:
        try:
            ports = list_listening_ports()
        except Exception:
            ports = []
        self.set_ports(ports)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self.tree.topLevelItemCount() == 0:
            self.refresh()
