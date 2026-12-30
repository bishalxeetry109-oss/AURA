"""Regression coverage for the main-section (editor workspace) frontend upgrade."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.editor_toolbar import EditorToolbar


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    win = MainWindow(state)
    win.resize(1280, 820)
    win.show()
    return win


def test_editor_toolbar_groups_buttons_into_capsules(qapp) -> None:
    bar = EditorToolbar()
    calls: list[str] = []
    group = bar.add_group()
    bar.add_button("one", "search", "One", lambda: calls.append("one"))
    bar.add_button("two", "split", "Two", lambda: calls.append("two"), checkable=True)
    bar.end_group()
    bar.add_button("three", "file", "Three", lambda: calls.append("three"))
    group_lay = group.layout()
    assert group.objectName() == "editorToolGroup"
    assert group_lay.count() == 2
    assert bar.button("one").parent() is group
    assert bar.button("three").parent() is bar
    bar.button("one").click()
    bar.button("three").click()
    assert calls == ["one", "three"]
    bar.set_button_checked("two", True)
    assert bar.button("two").isChecked()
    assert bar.button_checked("two") is True
    bar.close()


def test_context_bar_identifies_the_active_file(qapp, tmp_path: Path) -> None:
    root = tmp_path / "proj"
    (root / "pkg").mkdir(parents=True)
    target = root / "pkg" / "alpha.py"
    target.write_text("print('hi')\n", encoding="utf-8")
    win = _window(tmp_path)
    try:
        win.editor_tabs.set_workspace_root(str(root))
        assert win.editor_toolbar.context_text()[0] == "No file open"
        win.editor_tabs.open_file(str(target))
        qapp.processEvents()
        name, detail, badge = win.editor_toolbar.context_text()
        assert name == "alpha.py"
        assert detail == "pkg"
        assert badge == "Python"
        win.editor_tabs.close_tab(0)
        qapp.processEvents()
        assert win.editor_toolbar.context_text()[0] == "No file open"
    finally:
        win.close()


def test_toolbar_state_reflects_editor_toggles(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    try:
        cfg = win.state.config_service.config.editor
        assert win.editor_toolbar.button("minimap").isCheckable()
        assert win.editor_toolbar.button("word_wrap").isCheckable()
        assert win.editor_toolbar.button_checked("minimap") == bool(cfg.minimap)
        before = bool(cfg.word_wrap)
        win.editor_toolbar.button("word_wrap").click()
        qapp.processEvents()
        assert bool(win.state.config_service.config.editor.word_wrap) is (not before)
        assert win.editor_toolbar.button_checked("word_wrap") is (not before)
        before_minimap = bool(cfg.minimap)
        win.editor_toolbar.button("minimap").click()
        qapp.processEvents()
        assert bool(win.state.config_service.config.editor.minimap) is (not before_minimap)
        assert win.editor_toolbar.button_checked("minimap") is (not before_minimap)
    finally:
        win.close()


def test_new_tab_button_lives_in_the_tab_corner(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    try:
        button = win._editor_new_tab_button
        assert button.objectName() == "editorNewTabButton"
        assert not button.isHidden()
        button.click()
        qapp.processEvents()
        assert win.editor_tabs.count() == 1
    finally:
        win.close()


def test_active_group_carries_the_rim_marker(qapp, tmp_path: Path) -> None:
    source = tmp_path / "mod.py"
    source.write_text("value = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    try:
        win.editor_tabs.open_file(str(source))
        qapp.processEvents()
        assert win.editor_tabs.property("activeGroup") is True
        assert not win.editor_tabs_b.property("activeGroup")
    finally:
        win.close()


def test_main_section_qss_ships_last_and_balanced() -> None:
    for theme in ("dark", "light", "aurora", "kali", "cyber"):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        assert "Main section" in qss
        for marker in (
            "QFrame#editorToolbar",
            "QFrame#editorToolGroup",
            "QLabel#editorToolbarBadge",
            'QTabWidget#editorTabs[activeGroup="true"]::pane',
            "QToolButton#breadcrumbSegment:hover",
            "QToolButton#editorNewTabButton",
        ):
            assert marker in qss, marker
        if "Luminous Depth" in qss:
            assert qss.index("Main section") > qss.index("Luminous Depth")


def test_tab_bar_renders_with_the_active_glow(qapp, tmp_path: Path) -> None:
    tabs = EditorTabs()
    tabs.resize(640, 420)
    tabs.show()
    first = tmp_path / "one.py"
    second = tmp_path / "two.py"
    first.write_text("a = 1\n", encoding="utf-8")
    second.write_text("b = 2\n", encoding="utf-8")
    tabs.open_file(str(first))
    tabs.open_file(str(second))
    qapp.processEvents()
    try:
        bar = tabs.tabBar()
        assert hasattr(bar, "_paint_active_glow")
        assert not tabs.grab().isNull()
        assert bar.currentIndex() == 1
    finally:
        tabs.close()
