"""UI-18 design language: default identity, surface tokens and ambient gating."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from PySide6.QtTest import QTest

from aura.core.config import AppConfig
from aura.ui.theme.palettes import KALI
from aura.ui.theme.tokens import build_qss, resolve_theme


def test_default_theme_uses_the_kali_identity() -> None:
    assert AppConfig().theme == "kali"
    assert resolve_theme(AppConfig().theme) == "kali"


def test_surface_tokens_cover_hover_and_active_states() -> None:
    assert KALI["surface_hover"] == "#202b40"
    assert KALI["surface_active"] == "#28344b"
    assert KALI["bg_secondary"] == "#0d111a"
    assert KALI["glass_elevated"] == "rgba(27, 36, 53, 0.86)"
    qss = build_qss("kali")
    assert KALI["surface_hover"] in qss
    assert KALI["sidebar"] in qss
    assert KALI["editor_bg"] in qss


def test_checkboxes_have_visible_focus_and_disabled_states() -> None:
    qss = build_qss("kali")
    assert "QCheckBox:focus, QRadioButton:focus" in qss
    assert "QCheckBox:disabled, QRadioButton:disabled" in qss


def test_ambient_holds_frame_while_agent_streams(qapp, app_state, monkeypatch) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    try:
        assert win._aurora_timer.isActive()
        monkeypatch.setattr(win.chat_panel, "is_running", lambda: True)
        calls: list[object] = []
        monkeypatch.setattr(win, "update", lambda *a, **k: calls.append(a))
        win._tick_aurora()
        assert calls == []
        assert win.editor_tabs._welcome.orb._animated is False
        monkeypatch.setattr(win.chat_panel, "is_running", lambda: False)
        win._tick_aurora()
        assert len(calls) == 1
        assert win.editor_tabs._welcome.orb._animated is True
    finally:
        win.close()

def test_narrow_window_collapses_secondary_docks_and_restores(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.theme.tokens import BREAKPOINTS

    win = MainWindow(app_state)
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        assert win.chat_dock.isVisible()
        assert win.explorer_dock.isVisible()
        win.resize(BREAKPOINTS["narrow_agent"] - 20, 800)
        qapp.processEvents()
        assert not win.chat_dock.isVisible()
        assert win.explorer_dock.isVisible()
        win.resize(BREAKPOINTS["narrow_explorer"] - 20, 700)
        qapp.processEvents()
        assert not win.explorer_dock.isVisible()
        win.resize(1400, 900)
        qapp.processEvents()
        assert win.chat_dock.isVisible()
        assert win.explorer_dock.isVisible()
    finally:
        win.close()


def test_user_can_keep_a_dock_open_on_a_narrow_window(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.theme.tokens import BREAKPOINTS

    win = MainWindow(app_state)
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        win.resize(BREAKPOINTS["narrow_agent"] - 20, 800)
        qapp.processEvents()
        assert not win.chat_dock.isVisible()
        win._show_chat_dock(True)
        qapp.processEvents()
        win.resize(BREAKPOINTS["narrow_agent"] - 60, 800)
        qapp.processEvents()
        assert win.chat_dock.isVisible()
    finally:
        win.close()


def test_narrow_window_compacts_status_bar_and_command_center(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        assert win.command_center.text().startswith("⌕  Search files")
        assert win._command_keycap.isVisible()
        assert win.model_label.isVisible()
        win.resize(1000, 640)
        qapp.processEvents()
        QTest.qWait(20)
        qapp.processEvents()
        if win.command_center.isVisible():
            assert win.command_center.text() == "⌕  Search"
        assert not win._command_keycap.isVisible()
        assert not win.model_label.isVisible()
        assert not win.notification_button.isVisible()
        assert win.lang_label.isVisible()
        assert win.cursor_label.isVisible()
        win.resize(1400, 900)
        qapp.processEvents()
        QTest.qWait(20)
        qapp.processEvents()
        assert win.command_center.text().startswith("⌕  Search files")
        assert win.model_label.isVisible()
    finally:
        win.close()


def test_model_dialog_action_buttons_do_not_clip(qapp) -> None:
    import time

    from aura.core.config import AppConfig
    from aura.ui.dialogs.model_dialog import ModelDialog

    dlg = ModelDialog(AppConfig())
    dlg.show()
    names = (
        "refresh_runtime_btn",
        "start_ollama_btn",
        "stop_ollama_btn",
        "apply_kilo_btn",
        "test_kilo_btn",
    )
    for _ in range(50):
        qapp.processEvents()
        if all(
            getattr(dlg, name).width() >= getattr(dlg, name).sizeHint().width()
            for name in names
        ):
            break
        time.sleep(0.01)
    try:
        for name in names:
            button = getattr(dlg, name)
            assert button.width() >= button.sizeHint().width(), name
    finally:
        dlg.close()


def test_extension_cards_fit_a_narrow_sidebar(qapp) -> None:
    from aura.ui.qt import QLabel
    from aura.ui.widgets.extensions_view import ExtensionsView

    view = ExtensionsView()
    view.resize(220, 700)
    view.show()
    view.refresh_from_manager(None)
    qapp.processEvents()
    try:
        assert view._cards
        for card in view._cards:
            for badge in card.findChildren(QLabel, "extensionBadge"):
                assert badge.width() >= badge.sizeHint().width()
            if card.action_button is not None:
                assert card.action_button.width() >= card.action_button.sizeHint().width()
    finally:
        view.close()


def test_git_panel_actions_fit_a_narrow_sidebar(qapp) -> None:
    from aura.ui.qt import QPushButton
    from aura.ui.widgets.git_panel import GitPanel

    panel = GitPanel()
    panel.resize(220, 700)
    panel.show()
    qapp.processEvents()
    try:
        buttons = panel.findChildren(QPushButton, "compactButton")
        assert buttons
        for button in buttons:
            if button.isVisibleTo(panel):
                assert button.width() >= button.sizeHint().width(), button.text()
    finally:
        panel.close()


def test_git_details_handles_repo_without_commits(qapp, tmp_path) -> None:
    import subprocess

    from aura.ui.widgets.git_details_panel import GitDetailsPanel

    try:
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True, capture_output=True)
    except Exception as exc:
        pytest.skip(f"git unavailable: {exc}")
    (tmp_path / "a.py").write_text("print('hi')\n", encoding="utf-8")
    panel = GitDetailsPanel()
    panel.set_root(str(tmp_path))
    panel.refresh()
    try:
        text = panel.body.toPlainText()
        assert "does not have any commits yet" not in text
        assert "(no commits)" in text
        assert "a.py" in text
    finally:
        panel.close()


def test_bottom_panel_tabs_have_icons_and_tooltips(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    try:
        tabs = win._panel_tabs
        assert tabs.count() == 7
        icons = set(win._panel_tab_icon_names)
        assert icons == set(range(tabs.count()))
        for index in range(tabs.count()):
            assert not tabs.tabIcon(index).isNull(), tabs.tabText(index)
            assert tabs.tabToolTip(index), tabs.tabText(index)
    finally:
        win.close()


def test_activity_rail_arrow_keys_move_focus(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.qt import QKeyEvent, Qt
    from aura.ui.widgets.sidebar_3d import RailButton3D

    win = MainWindow(app_state)
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        rail = win.nav_rail
        buttons = [b for b in rail.findChildren(RailButton3D) if b.isVisibleTo(rail)]
        assert len(buttons) >= 2
        buttons.sort(key=lambda b: b.mapTo(rail, b.rect().topLeft()).y())
        buttons[0].setFocus()
        qapp.processEvents()
        qapp.sendEvent(
            buttons[0],
            QKeyEvent(
                QKeyEvent.Type.KeyPress,
                Qt.Key.Key_Down,
                Qt.KeyboardModifier.NoModifier,
            ),
        )
        qapp.processEvents()
        assert qapp.focusWidget() is buttons[1]
    finally:
        win.close()

def test_find_bar_wraps_into_two_rows_in_a_narrow_editor(qapp) -> None:
    from aura.ui.qt import QPushButton
    from aura.ui.widgets.code_editor import CodeEditor

    editor = CodeEditor(None, engine="native")
    editor.resize(662, 480)
    editor.show()
    editor.find_bar.setVisible(True)
    qapp.processEvents()
    try:
        buttons = [
            b for b in editor.find_bar.findChildren(QPushButton) if b.isVisible() and b.text()
        ]
        assert buttons
        for button in buttons:
            assert button.width() >= button.sizeHint().width(), button.text()
    finally:
        editor.close()


def test_editor_tabs_keep_a_readable_minimum_width() -> None:
    qss = build_qss("kali")
    assert "min-width: 88px;" in qss
    assert "max-width: 220px;" in qss


def test_theme_picker_reflows_on_narrow_widths(qapp) -> None:
    from aura.ui.widgets.theme_picker import ThemePicker

    picker = ThemePicker("kali")
    picker.resize(420, 170)
    picker.show()
    qapp.processEvents()
    try:
        swatches = [picker.swatch(key) for key in ("dark", "light", "cursor", "cyber", "aurora", "kali", "system")]
        ys = {swatch.mapTo(picker, swatch.rect().topLeft()).y() for swatch in swatches}
        assert len(ys) >= 2
        for swatch in swatches:
            right = swatch.mapTo(picker, swatch.rect().topLeft()).x() + swatch.width()
            assert right <= picker.width()
    finally:
        picker.close()


def test_compaction_respects_active_status_message(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        win.statusBar().showMessage("Working on it", 5000)
        qapp.processEvents()
        win._sync_statusbar_compact()
        for widget in win._status_left_widgets:
            assert not widget.isVisible()
    finally:
        win.close()


def test_hero_title_metrics_are_cached(qapp) -> None:
    from aura.ui.widgets import welcome_hero
    from aura.ui.widgets.welcome_hero import GradientTitle

    welcome_hero._TITLE_METRICS_CACHE.clear()
    first = GradientTitle("KALI IDE")
    second = GradientTitle("KALI IDE")
    try:
        assert "KALI IDE" in welcome_hero._TITLE_METRICS_CACHE
        assert first.height() == second.height()
    finally:
        first.close()
        second.close()


def test_history_filter_buttons_stay_compact(qapp) -> None:
    from aura.ui.widgets.session_history import SessionHistoryPage

    page = SessionHistoryPage()
    page.resize(1200, 700)
    page.show()
    qapp.processEvents()
    try:
        buttons = list(page._filter_buttons.values())
        for button in buttons:
            assert button.width() <= button.sizeHint().width() + 8
        assert max(b.x() for b in buttons) > page.width() // 2
    finally:
        page.close()



def test_agent_quick_start_labels_fit_their_tiles(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.qt import QFont, QFontMetrics
    from aura.ui.widgets.starter_tile import StarterTile

    win = MainWindow(app_state)
    win.resize(1440, 900)
    win.show()
    qapp.processEvents()
    try:
        tiles = win.chat_panel.findChildren(StarterTile)
        assert len(tiles) == 6
        font = QFont(tiles[0].font())
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.DemiBold)
        metrics = QFontMetrics(font)
        for tile in tiles:
            available = tile.width() - 55 - 28
            assert available > 24
            assert metrics.horizontalAdvance(tile.text()) <= available, tile.text()
    finally:
        win.close()


def test_agent_quick_start_grid_reflows_when_the_dock_is_narrow(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets.starter_tile import StarterTile

    win = MainWindow(app_state)
    win.resize(1440, 900)
    win.show()
    qapp.processEvents()
    # Let the deferred shell-size pass finish before exercising a manual dock width.
    qapp.processEvents()
    try:
        panel = win.chat_panel
        tiles = panel.findChildren(StarterTile)
        assert len(tiles) == 6
        panel._reflow_starter_grid(340)
        qapp.processEvents()
        lefts = {tile.mapTo(panel, tile.rect().topLeft()).x() for tile in tiles}
        assert len(lefts) == 1
        assert panel.empty_card.minimumSizeHint().width() <= 340
        panel._reflow_starter_grid(520)
        qapp.processEvents()
        lefts = {tile.mapTo(panel, tile.rect().topLeft()).x() for tile in tiles}
        assert len(lefts) == 2
    finally:
        win.close()


def test_sidebar_views_keep_a_compact_minimum_width(qapp) -> None:
    from aura.ui.widgets.run_debug_panel import RunDebugPanel
    from aura.ui.widgets.search_panel import SearchPanel

    search = SearchPanel()
    debug = RunDebugPanel()
    try:
        assert search.minimumSizeHint().width() <= 320
        assert debug.minimumSizeHint().width() <= 400
        assert search.expand_all_button.accessibleName() == "Expand all file groups"
        assert search.collapse_all_button.accessibleName() == "Collapse all file groups"
    finally:
        search.close()
        debug.close()
