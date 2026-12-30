"""Ports panel and OS port-table parsing (UI-07)."""
from __future__ import annotations

from aura.core.port_scanner import PortInfo, parse_unix_ss, parse_windows_netstat

NETSTAT = """
Active Connections

  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1120
  TCP    127.0.0.1:5173         0.0.0.0:0              LISTENING       4321
  TCP    127.0.0.1:5173         0.0.0.0:0              LISTENING       4321
  TCP    127.0.0.1:9000         127.0.0.1:60000        ESTABLISHED     999
  TCP    [::]:445               [::]:0                 LISTENING       4
"""

SS = """State  Recv-Q Send-Q Local Address:Port Peer Address:Port Process
LISTEN 0      128          0.0.0.0:22       0.0.0.0:*     users:(("sshd",pid=12,fd=3))
LISTEN 0      128             [::]:80          [::]:*     users:(("nginx",pid=34,fd=4))
"""


def test_parse_windows_netstat_filters_listening() -> None:
    rows = parse_windows_netstat(NETSTAT, {1120: "svchost.exe", 4321: "node.exe"})
    assert [(r.port, r.process) for r in rows] == [
        (135, "svchost.exe"),
        (5173, "node.exe"),
        (445, ""),
    ]
    assert rows[0].pid == 1120
    assert rows[2].address == "[::]"


def test_parse_unix_ss() -> None:
    rows = parse_unix_ss(SS)
    assert [(r.port, r.process, r.pid) for r in rows] == [(22, "sshd", 12), (80, "nginx", 34)]


def test_ports_panel_lists_rows(qapp) -> None:
    from aura.ui.widgets.ports_panel import PortsPanel

    panel = PortsPanel()
    panel.set_ports(
        [
            PortInfo("tcp", "127.0.0.1", 5173, 4321, "node.exe"),
            PortInfo("tcp", "0.0.0.0", 8000, 0, ""),
        ]
    )
    assert panel.tree.topLevelItemCount() == 2
    assert panel.tree.topLevelItem(0).text(0) == "5173"
    assert panel.tree.topLevelItem(0).text(1) == "node.exe"
    assert "2 listening ports" in panel.status_label.text()
    panel.set_ports([])
    assert "No listening ports" in panel.status_label.text()


def test_ports_rows_paint_as_glass_slabs(qapp) -> None:
    from aura.ui.widgets.ports_panel import PortsPanel
    from aura.ui.widgets.sidebar_3d import CompactRowDelegate

    panel = PortsPanel()
    panel.resize(680, 280)
    panel.set_ports(
        [
            PortInfo("tcp", "127.0.0.1", 5173, 4321, "node.exe"),
            PortInfo("tcp", "0.0.0.0", 8000, 0, ""),
        ]
    )
    panel.show()
    qapp.processEvents()
    try:
        assert isinstance(panel.tree.itemDelegate(), CompactRowDelegate)
        rest = panel.tree.viewport().grab().toImage()
        panel.tree.setCurrentItem(panel.tree.topLevelItem(0))
        qapp.processEvents()
        selected = panel.tree.viewport().grab().toImage()
        assert not rest.isNull() and not selected.isNull()
        assert rest != selected
    finally:
        panel.close()


def test_bottom_panel_includes_ports_tab(qapp, tmp_path) -> None:
    from pathlib import Path

    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = Path(tmp_path) / "config.json"
    state.initialize()
    win = MainWindow(state)
    titles = [win._panel_tabs.tabText(i) for i in range(win._panel_tabs.count())]
    assert "Ports" in titles
    assert win._panel_tabs.widget(titles.index("Ports")) is win.ports_panel
    win.close()
