"""Panel headers are painted as raised glass tabs (Living Chrome, slice 2)."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QImage, QPainter, QRectF, Qt
from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.primitives import SectionHeader, paint_panel_tab


def _tab_frame(hover: float, theme: str = "aurora", size=(240, 28)) -> QImage:
    image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert paint_panel_tab(painter, QRectF(0, 0, size[0], size[1]), hover, PALETTES[theme])
    painter.end()
    return image


def test_tab_paints_hover_lift_and_theme_variants(qapp) -> None:
    resting = _tab_frame(0.0)
    hovered = _tab_frame(1.0)
    assert resting != hovered
    assert _tab_frame(0.0, theme="light") != resting
    # The accent pillar sits on the left edge of the slab.
    pillar = resting.pixelColor(7, 14)
    rest = resting.pixelColor(120, 14)
    assert pillar != rest


def test_tab_rejects_degenerate_rects(qapp) -> None:
    image = QImage(4, 4, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    assert not paint_panel_tab(painter, QRectF(0, 0, 2, 2), 0.0, PALETTES["aurora"])
    painter.end()


def _render_header(header: SectionHeader, hover: float) -> QImage:
    header.set_hover_level(hover)
    image = QImage(header.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    header.render(image)
    return image


def test_section_header_paints_a_tab_and_tracks_hover(qapp) -> None:
    header = SectionHeader("Checks")
    header.resize(280, 30)
    header.ensurePolished()
    assert header.hover_level() == 0.0
    resting = _render_header(header, 0.0)
    hovered = _render_header(header, 1.0)
    assert header.hover_level() == 1.0
    assert resting != hovered


def test_section_header_keeps_its_public_api(qapp) -> None:
    calls: list[int] = []
    header = SectionHeader("Recent runs", "Run", lambda: calls.append(1))
    assert header.label.text() == "RECENT RUNS"
    header.set_title("History")
    assert header.label.text() == "HISTORY"
    assert header.action_button is not None
    header.action_button.click()
    assert calls == [1]


def test_panel_tab_qss_lands_in_the_depth_layer() -> None:
    qss = build_qss("dark")
    assert qss.count("{") == qss.count("}")
    assert "QToolButton#openEditorsHeader" in qss
    assert "border-left: 2px solid" in qss
    assert "QTabBar::close-button:hover" in qss
    assert "QTabBar::close-button:pressed" in qss
    assert "QTabBar::close-button:focus" in qss
    assert "QSplitter#diffSplitter::handle:hover" in qss


def test_depth_tab_bar_names_close_buttons(qapp) -> None:
    from aura.ui.qt import QTabBar
    from aura.ui.widgets.editor_tabs import _DepthTabBar

    bar = _DepthTabBar()
    bar.setTabsClosable(True)
    bar.addTab("alpha.py")
    bar.addTab("beta.py")
    bar.resize(420, 34)
    bar.show()
    qapp.processEvents()
    qapp.processEvents()
    names = []
    for index in range(bar.count()):
        button = bar.tabButton(index, QTabBar.ButtonPosition.RightSide)
        if button is not None:
            names.append(button.accessibleName())
    assert "Close alpha.py" in names
    assert "Close beta.py" in names
    bar.close()


def test_depth_tab_bar_paints_recessed_slabs_and_hover_lift(qapp) -> None:
    from aura.ui.widgets.editor_tabs import _DepthTabBar

    bar = _DepthTabBar()
    bar.addTab("alpha.py")
    bar.addTab("beta.py")
    bar.setCurrentIndex(0)
    bar.resize(420, 34)
    bar.show()
    qapp.processEvents()
    try:
        rest = bar.grab().toImage()
        bar._hover_index = 1  # noqa: SLF001
        bar.update()
        qapp.processEvents()
        hovered = bar.grab().toImage()
        assert not rest.isNull() and not hovered.isNull()
        assert rest != hovered
    finally:
        bar.close()


def test_diff_view_theme_carries_specular_edge(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    base = dict(PALETTES["aurora"])
    view.apply_theme(base)
    plain = view.styleSheet()
    view.apply_theme(dict(base, specular_weight=0.96))
    heavier = view.styleSheet()
    assert "border-left:2px solid" in plain
    assert plain != heavier
    view.close()


def test_side_by_side_diff_edges_follow_specular_weight(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import SideBySideDiffView

    view = SideBySideDiffView()
    base = dict(PALETTES["aurora"])
    view.set_tokens(base)
    plain = view._left.styleSheet()
    view.set_tokens(dict(base, specular_weight=0.96))
    heavier = view._left.styleSheet()
    assert "border-left:2px solid" in plain
    assert plain != heavier
    assert view._right.styleSheet() == heavier
    view.close()


def test_side_by_side_diff_panes_have_focus_ring(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import SideBySideDiffView

    view = SideBySideDiffView()
    view.set_tokens(PALETTES["aurora"])
    assert "QPlainTextEdit:focus" in view._left.styleSheet()
    assert "QPlainTextEdit:focus" in view._right.styleSheet()
    view.close()


def test_side_by_side_diff_uses_a_resizable_splitter(qapp) -> None:
    from aura.ui.widgets.diff_view import SideBySideDiffView

    view = SideBySideDiffView()
    assert view._splitter.objectName() == "diffSplitter"
    assert view._splitter.count() == 2
    assert view._splitter.widget(0) is view._left
    assert view._splitter.widget(1) is view._right
    assert not view._splitter.childrenCollapsible()
    view.close()


def test_unified_diff_hunk_rows_read_as_headers(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff("a = 1\nb = 2\n", "a = 1\nb = 3\n")
    found = False
    block = view.document().begin()
    while block.isValid():
        if "@@" in block.text():
            assert block.text().startswith("\u25be ")
            fragment = block.begin().fragment()
            fmt = fragment.charFormat()
            assert fmt.background().color().alpha() > 0
            assert fmt.fontWeight() >= 600
            found = True
            break
        block = block.next()
    assert found
    view.close()


def test_unified_diff_hunks_collapse_and_expand(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff(
        "a = 1\nb = 2\nc = 3\n",
        "a = 1\nb = 9\nc = 3\nd = 4\n",
    )
    ranges = view._hunk_ranges()
    assert ranges
    start, end = ranges[0]
    assert end > start + 1
    view._toggle_hunk(start, end)
    hunk_block = view.document().findBlockByNumber(start)
    assert hunk_block.text().startswith("\u25b8 ")
    assert "lines folded" in hunk_block.text()
    assert start in view._collapsed_hunks
    assert view.document().findBlockByNumber(start + 1).isVisible() is False
    view._toggle_hunk(start, end)
    assert hunk_block.text().startswith("\u25be ")
    assert "lines folded" not in hunk_block.text()
    assert start not in view._collapsed_hunks
    assert view.document().findBlockByNumber(start + 1).isVisible() is True
    view.close()


def test_hunk_row_toggles_from_the_keyboard(qapp) -> None:
    from aura.ui.qt import QEvent, QKeyEvent, QTextCursor
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff("a = 1\nb = 2\nc = 3\n", "a = 1\nb = 9\nc = 3\nd = 4\n")
    start, _end = view._hunk_ranges()[0]
    hunk_block = view.document().findBlockByNumber(start)
    view.setTextCursor(QTextCursor(hunk_block))
    press = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    view.keyPressEvent(press)
    assert start in view._collapsed_hunks
    view.setTextCursor(QTextCursor(view.document().findBlockByNumber(start)))
    space = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
    view.keyPressEvent(space)
    assert start not in view._collapsed_hunks
    view.close()


def test_diff_selection_uses_theme_selection_colour(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView, SideBySideDiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    assert "selection-background-color" in view.styleSheet()
    assert PALETTES["aurora"]["selection"] in view.styleSheet()
    view.close()

    side = SideBySideDiffView()
    side.set_tokens(PALETTES["aurora"])
    assert "selection-background-color" in side._left.styleSheet()
    side.close()


def test_hunk_toggle_announces_on_the_status_bar(qapp) -> None:
    from aura.ui.qt import QMainWindow
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    window = QMainWindow()
    view = DiffView()
    window.setCentralWidget(view)
    view.apply_theme(PALETTES["aurora"])
    view.set_diff("a = 1\nb = 2\nc = 3\n", "a = 1\nb = 9\nc = 3\nd = 4\n")
    start, end = view._hunk_ranges()[0]
    view._toggle_hunk(start, end)
    assert "Hunk folded" in window.statusBar().currentMessage()
    view._toggle_hunk(start, end)
    assert "Hunk expanded" in window.statusBar().currentMessage()
    window.close()


def test_diff_focus_ring_and_alt_change_step(qapp) -> None:
    from aura.ui.qt import QEvent, QKeyEvent, QTextCursor
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    assert "QTextEdit:focus" in view.styleSheet()
    assert "border-left: 2px solid rgba(" in view.styleSheet()

    view.set_diff(
        "\n".join(f"line_{i} = {i}" for i in range(30)) + "\n",
        "\n".join(f"line_{i} = {i if i not in (5, 22) else 999}" for i in range(30)) + "\n",
    )
    lines = sorted(mark[2] for mark in view._marks)
    assert len(lines) >= 2
    view.setTextCursor(QTextCursor(view.document().findBlockByNumber(0)))
    down = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier
    )
    view.keyPressEvent(down)
    assert view.textCursor().blockNumber() == lines[0]
    view.keyPressEvent(down)
    assert view.textCursor().blockNumber() == lines[1]
    up = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    view.keyPressEvent(up)
    assert view.textCursor().blockNumber() == lines[0]
    view.close()


def test_side_by_side_hunks_collapse(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import SideBySideDiffView

    view = SideBySideDiffView()
    view.set_tokens(PALETTES["aurora"])
    body = ["@@ -1,6 +1,6 @@", " a", "-b_old", "+b_new", " c", " d", " e"]
    view.set_diff_text("\n".join(body))
    ranges = view._hunk_rows()
    assert ranges
    start, end = ranges[0]
    assert end > start + 1
    assert view._left.document().findBlockByNumber(start).text().startswith("\u25be ")
    view._toggle_hunk_row(start, end)
    collapsed = view._left.document().findBlockByNumber(start).text()
    assert collapsed.startswith("\u25b8 ")
    assert "rows folded" in collapsed
    assert view._left.document().findBlockByNumber(start + 1).isVisible() is False
    assert view._right.document().findBlockByNumber(start + 1).isVisible() is False
    view._toggle_hunk_row(start, end)
    assert view._left.document().findBlockByNumber(start).text().startswith("\u25be ")
    assert view._left.document().findBlockByNumber(start + 1).isVisible() is True
    view.close()


def test_side_by_side_selection_syncs_between_panes(qapp) -> None:
    from aura.ui.qt import QTextCursor
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import SideBySideDiffView

    view = SideBySideDiffView()
    view.set_tokens(PALETTES["aurora"])
    view.set_diff_text("\n".join(["@@ -1,3 +1,3 @@", " a", "-b", "+c"]))
    cursor = view._left.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(6, QTextCursor.MoveMode.KeepAnchor)
    view._left.setTextCursor(cursor)
    qapp.processEvents()
    mirror = view._right.textCursor()
    assert mirror.hasSelection()
    assert mirror.anchor() == cursor.anchor()
    assert mirror.position() == cursor.position()
    view.close()


def test_unified_diff_emphasises_changed_words(qapp) -> None:
    from aura.ui.qt import QFont
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff("value = foo(1)\n", "value = bar(1)\n")
    emphasised = False
    block = view.document().begin()
    while block.isValid():
        if block.text().startswith("+"):
            iterator = block.begin()
            while not iterator.atEnd():
                fmt = iterator.fragment().charFormat()
                if (
                    fmt.fontWeight() >= QFont.Weight.Bold
                    and fmt.background().color().alpha() > 40
                ):
                    emphasised = True
                iterator += 1
        block = block.next()
    assert emphasised
    view.close()


def test_unified_diff_tints_change_rows(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff("a = 1\nb = 2\n", "a = 1\nb = 9\n")
    tinted = False
    block = view.document().begin()
    while block.isValid():
        text = block.text()
        if text.startswith(("+", "-")):
            fmt = block.begin().fragment().charFormat()
            if fmt.background().color().alpha() > 0:
                tinted = True
        block = block.next()
    assert tinted
    view.close()


def test_side_by_side_row_hover_highlights_both_panes(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import SideBySideDiffView

    view = SideBySideDiffView()
    view.set_tokens(PALETTES["aurora"])
    view.set_diff_text("\n".join(["@@ -1,3 +1,3 @@", " a", "-b", "+c"]))
    view._set_hover_row(2)
    left = view._left.extraSelections()
    right = view._right.extraSelections()
    assert len(left) == 1
    assert len(right) == 1
    assert left[0].cursor.blockNumber() == 2
    assert right[0].cursor.blockNumber() == 2
    assert left[0].format.background().color().alpha() > 0
    view._set_hover_row(None)
    assert view._left.extraSelections() == []
    assert view._right.extraSelections() == []
    view.close()


def test_unified_hunk_click_anywhere_on_the_row_toggles(qapp) -> None:
    from aura.ui.qt import QEvent, QMouseEvent, QPointF, QTextCursor
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff("a = 1\nb = 2\nc = 3\n", "a = 1\nb = 9\nc = 3\nd = 4\n")
    view.resize(540, 170)
    view.show()
    qapp.processEvents()
    start, _end = view._hunk_ranges()[0]
    block = view.document().findBlockByNumber(start)
    rect = view.cursorRect(QTextCursor(block))
    position = QPointF(min(rect.right() + 140, view.viewport().width() - 4), rect.center().y())
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        position,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mousePressEvent(press)
    assert start in view._collapsed_hunks
    view.close()


def test_toggle_diff_rail_command_flips_the_setting(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    try:
        before = win.state.config_service.config.editor.diff_overview_rail
        win._toggle_diff_overview_rail()
        assert win.state.config_service.config.editor.diff_overview_rail is (not before)
        win._toggle_diff_overview_rail()
        assert win.state.config_service.config.editor.diff_overview_rail is before
    finally:
        win.close()


def test_side_by_side_diff_alt_step_moves_between_changes(qapp) -> None:
    from aura.ui.qt import QEvent, QKeyEvent, QTextCursor
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import SideBySideDiffView

    view = SideBySideDiffView()
    view.set_tokens(PALETTES["aurora"])
    body = ["@@ -1,12 +1,12 @@"]
    for i in range(12):
        if i == 6:
            body.append("-line_6 = 6")
            body.append("+line_6 = 999")
        else:
            body.append(f" line_{i} = {i}")
    view.set_diff_text("\n".join(body))
    assert len(view._change_rows) >= 2
    pane = view._left
    pane.setTextCursor(QTextCursor(pane.document().findBlockByNumber(0)))
    first = view._change_rows[0]
    down = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    assert view.eventFilter(pane, down) is True
    assert pane.textCursor().blockNumber() == first
    view.eventFilter(pane, down)
    assert pane.textCursor().blockNumber() == view._change_rows[1]
    up = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    view.eventFilter(pane, up)
    assert pane.textCursor().blockNumber() == first
    view.close()


def test_overview_rail_default_applies_to_new_views(qapp) -> None:
    from aura.ui.widgets.diff_view import DiffView, set_overview_rail_default

    try:
        set_overview_rail_default(False)
        view = DiffView()
        assert view.overview_rail_visible() is False
        view.show()
        qapp.processEvents()
        view.set_diff("a = 1\n", "a = 2\n")
        assert not view._rail.isVisible()
        view.close()
    finally:
        set_overview_rail_default(True)


def test_settings_round_trip_diff_overview_rail(qapp) -> None:
    from aura.core.config import AppConfig
    from aura.ui.widgets.settings_workspace import SettingsWorkspace

    config = AppConfig()
    workspace = SettingsWorkspace(config)
    config.editor.diff_overview_rail = False
    workspace.load_config(config)
    assert workspace.diff_overview_rail.isChecked() is False
    workspace.diff_overview_rail.setChecked(True)
    assert workspace.updated_config().editor.diff_overview_rail is True
    workspace.close()


def test_overview_rail_can_be_hidden(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff("a = 1\nb = 2\n", "a = 1\nb = 9\n")
    view.resize(520, 160)
    view.show()
    qapp.processEvents()
    assert view.overview_rail_visible()
    view.set_overview_rail_visible(False)
    assert not view._rail.isVisible()
    view.set_overview_rail_visible(True)
    assert view._rail.isVisible()
    view.close()


def test_overview_rail_hover_highlights_the_tick(qapp) -> None:
    from aura.ui.qt import QImage
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff("a = 1\nb = 2\nc = 3\n", "a = 1\nb = 9\nc = 3\nd = 4\n")
    view.resize(520, 170)
    view.show()
    qapp.processEvents()
    rail = view._rail
    fraction, _kind, line = rail._marks[-1]
    rail.resize(8, 90)
    y = fraction * rail.height()

    def _frame() -> QImage:
        image = QImage(8, 90, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        rail.render(image)
        return image

    rail._update_hover(y)
    assert rail.hover_line() == line
    hovered = _frame()
    rail._update_hover(rail.height() + 200.0)
    assert rail.hover_line() is None
    resting = _frame()
    assert hovered != resting
    view.close()


def test_unified_diff_shows_change_overview_rail(qapp) -> None:
    from aura.ui.qt import QImage
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff(
        "a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n",
        "a = 1\nb = 9\nc = 3\nd = 4\ne = 5\nf = 6\n",
    )
    rail = view._rail
    assert rail is not None
    assert rail.objectName() == "diffOverviewRail"
    assert rail.parentWidget() is view.viewport()
    assert len(rail._marks) >= 2
    assert {mark[1] for mark in rail._marks} <= {"add", "del"}
    assert all(0.0 <= mark[0] <= 1.0 for mark in rail._marks)

    rail.resize(8, 90)
    image = QImage(8, 90, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    rail.render(image)
    painted = any(
        image.pixelColor(x, y) != Qt.GlobalColor.black for y in range(90) for x in range(8)
    )
    assert painted
    view.close()


def test_overview_rail_tooltip_reports_the_changed_line(qapp) -> None:
    from aura.ui.qt import QEvent, QHelpEvent, QPoint
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff("a = 1\nb = 2\n", "a = 1\nb = 9\n")
    view.resize(520, 160)
    view.show()
    qapp.processEvents()
    rail = view._rail
    fraction, kind, line = rail._marks[-1]
    assert rail._kind_at(line) == kind
    assert rail._line_texts[line].strip() == "b = 9"
    y = int(fraction * rail.height())
    event = QHelpEvent(QEvent.Type.ToolTip, QPoint(3, y), QPoint(3, y))
    assert rail.event(event) is True
    view.close()


def test_overview_rail_click_jumps_to_the_change(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_view import DiffView

    view = DiffView()
    view.apply_theme(PALETTES["aurora"])
    view.set_diff(
        "\n".join(f"line_{i} = {i}" for i in range(30)) + "\n",
        "\n".join(f"line_{i} = {i if i != 22 else 999}" for i in range(30)) + "\n",
    )
    view.resize(560, 190)
    view.show()
    qapp.processEvents()
    rail = view._rail
    assert rail is not None
    fraction, _kind, line = rail._marks[-1]
    jumped: list[int] = []
    rail.jump_requested.connect(jumped.append)
    result = rail.jump_at(fraction * rail.height())
    assert result == line
    assert jumped == [line]
    assert view.textCursor().blockNumber() == line
    # A click far from any mark does nothing.
    if max(mark[0] for mark in rail._marks) < 0.9:
        assert rail.line_at(rail.height() - 0.5) is None
    view.close()
