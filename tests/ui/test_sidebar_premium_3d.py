"""Premium 3D sidebar: painted rail tiles, session cards and depth QSS."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.storage.db import SessionRecord
from aura.ui.qt import QEvent, QImage, QKeyEvent, QPainter, QRectF, QSize, Qt
from aura.ui.theme.qss.sidebar3d import sidebar_qss
from aura.ui.theme.tokens import build_qss, tokens_for
from aura.ui.widgets.sessions_sidebar import SessionRow
from aura.ui.widgets.sidebar_3d import RailButton3D, paint_glass_slab


def _record(session_id: str, title: str = "Sidebar 3D", age_seconds: float = 120) -> SessionRecord:
    now = time.time()
    return SessionRecord(
        session_id,
        "C:/project",
        "agent",
        [{"role": "user"}, {"role": "assistant"}],
        now - age_seconds,
        title,
        False,
        False,
    )


def test_sidebar_3d_qss_layer_present_and_balanced_for_every_theme() -> None:
    for name in ("dark", "light", "cursor", "cyber", "aurora"):
        qss = sidebar_qss(name, tokens_for(name))
        assert "Premium 3D sidebar" in qss
        assert "QTreeView#explorerTree::item:selected" in qss
        assert "QPushButton#sessionsNewButton:pressed:!disabled" in qss
        assert "QTreeWidget#flatTree::item:selected" in qss
        assert "QToolButton#searchOptionButton:checked" in qss
        full = build_qss(name)
        assert "Premium 3D sidebar" in full
        assert full.count("{") == full.count("}")


def test_paint_glass_slab_renders_opaque_pixels(qapp) -> None:
    image = QImage(120, 48, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    body = paint_glass_slab(painter, QRectF(0, 0, 120, 48), tokens_for("dark"), radius=12.0)
    painter.end()
    assert body.width() > 100
    center = image.pixelColor(60, 24)
    assert center.alpha() > 0


def test_rail_button_hover_respects_reduced_motion(qapp, monkeypatch) -> None:
    monkeypatch.setenv("AURA_REDUCED_MOTION", "1")
    btn = RailButton3D()
    btn._animate_hover(1.0)
    assert btn._hover == 1.0
    btn._pulse_sheen()
    assert btn._sheen is None


def test_rail_button_paints_distinct_idle_active_and_hover_states(qapp) -> None:
    btn = RailButton3D()
    btn.setProperty("railIcon", "files")
    btn.setFixedSize(40, 40)
    btn.setCheckable(True)
    btn.setIconSize(QSize(18, 18))
    btn.show()
    qapp.processEvents()
    idle = btn.grab().toImage()

    btn.setChecked(True)
    qapp.processEvents()
    active = btn.grab().toImage()

    btn._hover = 1.0
    btn.update()
    qapp.processEvents()
    hovered = btn.grab().toImage()

    assert not idle.isNull() and not active.isNull() and not hovered.isNull()
    assert idle != active
    assert active != hovered
    assert btn._hover_anim.duration() > 0
    assert btn._sheen_anim.duration() > 0
    assert btn.objectName() == "railButton"


def test_session_rows_paint_depth_and_hover_state(qapp) -> None:
    active = SessionRow(_record("a", "Active thread"), "a")
    active.resize(240, 54)
    active.show()
    idle = SessionRow(_record("b", "Idle thread"), "a")
    idle.resize(240, 54)
    idle.show()
    qapp.processEvents()

    active_img = active.grab().toImage()
    idle_img = idle.grab().toImage()
    assert not active_img.isNull() and not idle_img.isNull()
    assert active_img != idle_img

    idle._hover = 1.0
    idle._sheen = 0.5
    idle.update()
    qapp.processEvents()
    hovered_img = idle.grab().toImage()
    assert hovered_img != idle_img
    assert idle._hover_anim.duration() > 0


def test_session_row_keyboard_activation_and_focus(qapp) -> None:
    row = SessionRow(_record("k", "Keyboard thread"), "none")
    row.resize(240, 54)
    row.show()
    row.setFocus()
    qapp.processEvents()
    assert row.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert "Keyboard thread" in row.accessibleName()
    received: list[str] = []
    row.selected.connect(received.append)
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Space):
        event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
        qapp.sendEvent(row, event)
    assert received == ["k", "k"]


def test_session_groups_collapse_and_remember_state(qapp) -> None:
    from aura.ui.widgets.sessions_sidebar import SessionsSidebar

    sidebar = SessionsSidebar()
    sidebar._records = [
        _record("today", "Today thread", 1800),
        _record("yesterday", "Yesterday thread", 90000),
        _record("earlier", "Earlier thread", 86400 * 9),
    ]
    sidebar._rebuild()
    sidebar.resize(260, 480)
    sidebar.show()
    qapp.processEvents()

    assert {"Today", "Yesterday", "Earlier"} <= set(sidebar._groups)
    group = sidebar._groups["Today"]
    assert not group.is_collapsed()
    assert group._anim.duration() > 0

    group.set_collapsed(True, animate=False)
    qapp.processEvents()
    assert group.is_collapsed()
    assert group.body.maximumHeight() == 0
    assert "Today" in sidebar._collapsed_groups
    assert group.chevron.text() == "▸"

    sidebar._rebuild()
    qapp.processEvents()
    assert sidebar._groups["Today"].is_collapsed()

    sidebar._groups["Today"].set_collapsed(False, animate=False)
    qapp.processEvents()
    assert "Today" not in sidebar._collapsed_groups
    assert sidebar._groups["Today"].body.isVisible()

    sidebar.collapse_button.click()
    qapp.processEvents()
    assert all(group.is_collapsed() for group in sidebar._groups.values())
    assert "Expand all" in sidebar.collapse_button.toolTip()
    sidebar.collapse_button.click()
    qapp.processEvents()
    assert not any(group.is_collapsed() for group in sidebar._groups.values())
    sidebar.close()


def test_sessions_list_scrolls_with_sticky_group_header(qapp) -> None:
    from aura.ui.qt import QScrollArea
    from aura.ui.widgets.sessions_sidebar import SessionsSidebar

    sidebar = SessionsSidebar()
    sidebar._records = [
        _record(f"t{i}", f"Today thread {i}", 600) for i in range(8)
    ] + [
        _record(f"y{i}", f"Yesterday thread {i}", 90000) for i in range(6)
    ]
    sidebar._rebuild()
    sidebar.resize(260, 260)
    sidebar.show()
    qapp.processEvents()

    assert isinstance(sidebar.scroll, QScrollArea)
    assert sidebar.scroll.widgetResizable()
    bar = sidebar.scroll.verticalScrollBar()
    assert bar.maximum() > 0

    sidebar._update_sticky_headers()
    qapp.processEvents()
    assert sidebar._sticky.isHidden()
    assert sidebar.minimap.isVisible()
    assert not sidebar.minimap.grab().isNull()

    sidebar.minimap._scroll_to_ratio(1.0)
    qapp.processEvents()
    assert bar.value() > 0
    bar.setValue(bar.maximum() // 2)
    qapp.processEvents()
    sidebar._update_sticky_headers()
    qapp.processEvents()
    assert sidebar._sticky.isVisible()
    assert sidebar._sticky_group is not None
    assert sidebar._sticky.label.text() in {"TODAY", "YESTERDAY"}
    sidebar.close()


def test_explorer_tree_rows_paint_selection_slab(qapp, tmp_path: Path) -> None:
    from aura.ui.widgets.project_explorer import ProjectExplorer

    ws = tmp_path / "proj"
    ws.mkdir()
    (ws / "main.py").write_text("print('hi')\n", encoding="utf-8")
    explorer = ProjectExplorer()
    explorer.set_root(str(ws))
    explorer.resize(260, 240)
    explorer.show()
    qapp.processEvents()

    tree = explorer.tree
    index = explorer.proxy.mapFromSource(explorer.model.index(str(ws / "main.py")))
    assert index.isValid()
    idle = tree.viewport().grab().toImage()
    tree.setCurrentIndex(index)
    qapp.processEvents()
    selected = tree.viewport().grab().toImage()
    assert not idle.isNull() and not selected.isNull()
    assert idle != selected
    explorer.close()


def test_sessions_sidebar_persists_collapse_and_minimap_state(qapp) -> None:
    from aura.ui.widgets.sessions_sidebar import SessionsSidebar

    sidebar = SessionsSidebar()
    sidebar._records = [_record("a", "A", 600), _record("b", "B", 90000)]
    sidebar.apply_persisted_state(["Today"], minimap_visible=False)
    sidebar._rebuild()
    sidebar.resize(260, 300)
    sidebar.show()
    qapp.processEvents()

    assert sidebar._groups["Today"].is_collapsed()
    assert sidebar.persisted_state() == (["Today"], False)
    sidebar.set_minimap_enabled(True)
    assert sidebar.persisted_state()[1] is True
    sidebar.close()


def test_open_editor_rows_paint_active_and_hover_slabs(qapp) -> None:
    from aura.ui.widgets.open_editors import _OpenEditorRow

    active = _OpenEditorRow(0, "C:/project/main.py", False, True)
    active.resize(220, 24)
    active.show()
    idle = _OpenEditorRow(1, "C:/project/other.py", False, False)
    idle.resize(220, 24)
    idle.show()
    qapp.processEvents()

    active_img = active.grab().toImage()
    idle_img = idle.grab().toImage()
    assert not active_img.isNull() and not idle_img.isNull()
    assert active_img != idle_img

    idle._hover = 1.0
    idle._sheen = 0.5
    idle.update()
    qapp.processEvents()
    assert idle.grab().toImage() != idle_img


def test_command_palette_rows_paint_selection_slab(qapp) -> None:
    from aura.ui.widgets.command_palette import _PaletteRow

    row = _PaletteRow("Format Selection", "Edit", icon_name="sparkles", shortcut="Ctrl+K")
    row.resize(360, 30)
    row.show()
    qapp.processEvents()
    idle = row.grab().toImage()
    assert not idle.isNull()

    row.set_selected(True)
    qapp.processEvents()
    selected = row.grab().toImage()
    assert selected != idle

    row.set_selected(False)
    row._hover = 1.0
    row._sheen = 0.5
    row.update()
    qapp.processEvents()
    assert row.grab().toImage() != idle


def test_plan_step_cards_paint_state_variety(qapp) -> None:
    from aura.ui.widgets.plan_panel import _PlanStepCard

    pending = _PlanStepCard("pending")
    pending.resize(240, 44)
    pending.show()
    done = _PlanStepCard("completed")
    done.resize(240, 44)
    done.show()
    qapp.processEvents()
    pending_img = pending.grab().toImage()
    done_img = done.grab().toImage()
    assert not pending_img.isNull() and not done_img.isNull()
    assert pending_img != done_img

    pending._hover = 1.0
    pending._sheen = 0.5
    pending.update()
    qapp.processEvents()
    assert pending.grab().toImage() != pending_img


def test_settings_navigation_uses_painted_delegate(qapp) -> None:
    from aura.core.config import AppConfig
    from aura.ui.widgets.settings_workspace import SettingsWorkspace, _SettingsNavDelegate

    workspace = SettingsWorkspace(AppConfig())
    workspace.resize(900, 600)
    workspace.show()
    qapp.processEvents()
    nav = workspace.navigation
    assert isinstance(nav.itemDelegate(), _SettingsNavDelegate)
    idle = nav.viewport().grab().toImage()
    nav.setCurrentRow(2)
    qapp.processEvents()
    selected = nav.viewport().grab().toImage()
    assert not idle.isNull() and not selected.isNull()
    assert idle != selected
    workspace.close()


def test_extension_cards_paint_hover_slab(qapp) -> None:
    from aura.ui.widgets.extensions_view import ExtensionCard

    card = ExtensionCard(
        {
            "id": "mcp.demo",
            "kind": "mcp",
            "name": "Demo MCP server",
            "description": "Provides demo tools for the workspace.",
            "badge": "MCP",
            "enabled": True,
            "icon": "extensions",
        }
    )
    card.resize(240, 64)
    card.show()
    qapp.processEvents()
    idle = card.grab().toImage()
    assert not idle.isNull()
    card._hover = 1.0
    card._sheen = 0.5
    card.update()
    qapp.processEvents()
    assert card.grab().toImage() != idle
    assert card._hover_anim.duration() > 0


def test_open_editor_row_keyboard_activation_and_close(qapp) -> None:
    from aura.ui.widgets.open_editors import _OpenEditorRow

    row = _OpenEditorRow(3, "C:/project/main.py", False, False)
    row.resize(220, 24)
    row.show()
    qapp.processEvents()
    activated: list[int] = []
    closed: list[int] = []
    row.activated.connect(activated.append)
    row.close_requested.connect(closed.append)
    qapp.sendEvent(row, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
    qapp.sendEvent(row, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier))
    assert activated == [3]
    assert closed == [3]
    assert row.accessibleName().startswith("Open editor:")


def test_main_window_restores_and_saves_sessions_sidebar_state(qapp, tmp_path: Path) -> None:
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    state.config_service.config.sidebar.sessions_collapsed_groups = ["Yesterday"]
    state.config_service.config.sidebar.sessions_minimap_visible = False
    win = MainWindow(state)
    try:
        win.show()
        qapp.processEvents()
        assert win.sessions_sidebar._collapsed_groups == {"Yesterday"}
        assert win.sessions_sidebar.is_minimap_enabled() is False
        win.sessions_sidebar.set_minimap_enabled(True)
        assert state.config_service.config.sidebar.sessions_minimap_visible is True
    finally:
        win.close()


def test_agent_rail_width_transitions_animate(qapp, tmp_path: Path) -> None:
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    try:
        win.show()
        qapp.processEvents()
        win._motion_ok = True
        win._animate_dock_width(win.chat_dock, 480)
        animation = getattr(win, "_dock_width_anim", None)
        assert animation is not None
        assert animation.duration() == 180
    finally:
        win.close()


def test_main_window_activity_rail_uses_painted_3d_buttons(qapp, tmp_path: Path) -> None:
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    try:
        assert all(isinstance(btn, RailButton3D) for btn in win._rail_buttons.values())
        assert all(isinstance(btn, RailButton3D) for btn in win._rail_view_buttons.values())
    finally:
        win.close()
