"""VS Code parity: single-row chrome, preview tabs, explorer actions."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from PySide6.QtCore import Qt

from aura.ui.main_window import MainWindow


@pytest.fixture()
def window(qapp, app_state):
    win = MainWindow(app_state)
    win.resize(1440, 900)
    win.show()
    qapp.processEvents()
    yield win
    win.editor_tabs.close_all(force=True)
    for group in (getattr(win, "editor_tabs_b", None), getattr(win, "editor_tabs_c", None)):
        if group is not None:
            group.close_all(force=True)
    win.close()


def test_titlebar_lives_in_the_menubar_corner_within_window(window) -> None:
    assert window.menuBar().cornerWidget(Qt.Corner.TopRightCorner) is window.titlebar
    assert window.menuBar().height() == 32
    close_pos = window.btn_close.mapTo(window, window.btn_close.rect().topLeft())
    assert close_pos.x() + window.btn_close.width() <= window.width()
    assert window.btn_close.isVisible()


def test_preview_tab_is_replaced_and_promoted(window, app_state) -> None:
    root = Path(app_state.workspace.root)
    a = root / "a.py"
    b = root / "b.py"
    a.write_text("x = 1\n", encoding="utf-8")
    b.write_text("y = 2\n", encoding="utf-8")
    tabs = window.editor_tabs

    tabs.open_file(str(a), preview=True)
    tabs.open_file(str(b), preview=True)
    names = [Path(e.path).name for e in tabs._editors()]
    assert names == ["b.py"]
    assert tabs.is_preview(tabs.current_editor())

    tabs.open_file(str(a))
    names = [Path(e.path).name for e in tabs._editors()]
    assert names == ["b.py", "a.py"]
    assert tabs.is_preview(tabs.editor_for_path(str(b)))
    assert not tabs.is_preview(tabs.editor_for_path(str(a)))

    tabs.promote_preview(tabs.editor_for_path(str(b)))
    tabs.open_file(str(root / "c.py"), preview=True)
    names = [Path(e.path).name for e in tabs._editors()]
    assert "b.py" in names
    assert tabs.current_editor() is not None


def test_editing_a_preview_tab_promotes_it(window, app_state) -> None:
    root = Path(app_state.workspace.root)
    target = root / "edit.py"
    target.write_text("value = 1\n", encoding="utf-8")
    tabs = window.editor_tabs
    editor = tabs.open_file(str(target), preview=True)
    assert tabs.is_preview(editor)
    editor.editor.insertPlainText("value = 2\n")
    assert not tabs.is_preview(editor)
    editor.save()


def test_explorer_single_click_previews_and_open_to_side_splits(window, app_state) -> None:
    root = Path(app_state.workspace.root)
    target = root / "tree.py"
    target.write_text("x = 1\n", encoding="utf-8")
    window.explorer.set_root(str(root))
    window.explorer.refresh()
    index = window.explorer.tree.model().index(0, 0)
    window.explorer._on_clicked(index)
    window.explorer.file_preview_requested.emit(str(target))
    assert window.editor_tabs.is_preview(window.editor_tabs.current_editor())

    window.explorer.file_split_requested.emit(str(target))
    assert window.editor_tabs_b.isVisible()
    window.editor_tabs_b.close_all(force=True)


def test_tabs_dropdown_lists_open_editors_and_switches(window, app_state) -> None:
    root = Path(app_state.workspace.root)
    a = root / "a.py"
    b = root / "b.py"
    a.write_text("x = 1\n", encoding="utf-8")
    b.write_text("y = 2\n", encoding="utf-8")
    tabs = window.editor_tabs
    tabs.open_file(str(a))
    tabs.open_file(str(b))
    window._populate_tabs_menu()
    labels = [action.text() for action in window._tabs_menu.actions() if action.text()]
    assert "a.py" in labels and "b.py" in labels
    window._tabs_menu.actions()[0].trigger()
    assert Path(tabs.current_editor().path).name == "a.py"


def test_revert_file_discards_unsaved_changes_and_close_saved(
    window, app_state, monkeypatch
) -> None:
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard),
    )
    root = Path(app_state.workspace.root)
    target = root / "revert.py"
    target.write_text("original = 1\n", encoding="utf-8")
    other = root / "keep.py"
    other.write_text("keep = 1\n", encoding="utf-8")
    tabs = window.editor_tabs
    editor = tabs.open_file(str(target))
    editor.editor.insertPlainText("changed = 1\n")
    assert editor.is_dirty()
    assert window.editor_tabs.revert_editor(editor)
    assert not editor.is_dirty()
    assert editor.text() == "original = 1\n"
    tabs.open_file(str(other))
    assert tabs.close_saved() == 2
    assert tabs.count() == 0


def test_preview_tab_is_visually_muted_and_breadcrumbs_toggle(window, app_state) -> None:
    root = Path(app_state.workspace.root)
    target = root / "mute.py"
    target.write_text("x = 1\n", encoding="utf-8")
    tabs = window.editor_tabs
    editor = tabs.open_file(str(target), preview=True)
    from PySide6.QtGui import QColor

    preview_color = tabs.tabBar().tabTextColor(tabs.indexOf(editor))
    assert preview_color.name() == QColor(str(tabs._tokens["text_muted"])).name()
    tabs.promote_preview(editor)
    promoted_color = tabs.tabBar().tabTextColor(tabs.indexOf(editor))
    assert promoted_color.name() == QColor(str(tabs._tokens["text"])).name()

    assert editor.breadcrumb.isVisibleTo(editor)
    window._breadcrumbs_action.trigger()
    assert not editor.breadcrumb.isVisibleTo(editor)
    window._breadcrumbs_action.trigger()
    assert editor.breadcrumb.isVisibleTo(editor)


def test_minimap_surfaces_problem_markers(window, app_state, monkeypatch) -> None:
    root = Path(app_state.workspace.root)
    target = root / "diag.py"
    target.write_text("line_one = 1\nline_two = 2\n", encoding="utf-8")
    editor = window.editor_tabs.open_file(str(target))
    monkeypatch.setattr(
        window,
        "_collect_diagnostics_rows",
        lambda: [
            {
                "path": str(target),
                "line": 2,
                "column": 1,
                "severity": 1,
                "message": "boom",
            }
        ],
    )
    window._refresh_problems()
    assert editor.minimap._markers == [(2, 1)]
    assert not editor.minimap.grab().isNull()


def test_split_editor_opens_the_active_file_in_group_b(window, app_state) -> None:
    root = Path(app_state.workspace.root)
    target = root / "split.py"
    target.write_text("x = 1\n", encoding="utf-8")
    window.editor_tabs.open_file(str(target))
    window._toggle_split_editor()
    assert window.editor_tabs_b.isVisible()
    editor = window.editor_tabs_b.current_editor()
    assert editor is not None and Path(editor.path).name == "split.py"


def test_compare_with_saved_opens_a_diff_tab(window, app_state) -> None:
    root = Path(app_state.workspace.root)
    target = root / "compare.py"
    target.write_text("x = 1\n", encoding="utf-8")
    editor = window.editor_tabs.open_file(str(target))
    editor.editor.insertPlainText("y = 2\n")
    window._compare_active_file()
    keys = [key for key in window.editor_tabs._diff_tabs if key.startswith("compare:")]
    assert keys, "Compare with Saved should open a diff tab"
    diff_text = window.editor_tabs._diff_tabs[keys[0]]._diff_text
    assert "Working Copy/compare.py" in diff_text
    assert "+y = 2" in diff_text
    editor.set_text("x = 1\n")


def test_find_in_folder_scopes_search_include(window, app_state) -> None:
    root = Path(app_state.workspace.root)
    folder = root / "src"
    folder.mkdir(exist_ok=True)
    window._find_in_folder(str(folder))
    assert window.search_panel.include_edit.text() == "src"


def test_search_include_and_exclude_globs(qapp, tmp_path) -> None:
    from aura.ui.widgets.search_panel import SearchWorker, parse_path_globs

    (tmp_path / "a.py").write_text("needle = 1\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("needle = 2\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "c.py").write_text("needle = 3\n", encoding="utf-8")
    worker = SearchWorker(
        [str(tmp_path)],
        "needle",
        include=parse_path_globs("*.py"),
        exclude=parse_path_globs("tests/**"),
    )
    hits: list[str] = []
    worker.signals.result.connect(lambda path, line, text: hits.append(path))
    worker.run()
    assert [Path(hit).name for hit in hits] == ["a.py"]


def test_terminal_profiles_menu_creates_a_profile_session(window) -> None:
    import os

    term = window.terminal
    labels = [action.text() for action in term._new_terminal_menu.actions()]
    assert labels, "the New Terminal button should offer terminal profiles"
    before = term.tabs.count()
    shell = "cmd.exe" if os.name == "nt" else "/bin/sh"
    term.new_terminal(target=term.tabs, shell=shell)
    assert term.tabs.count() == before + 1
    assert term.tabs.currentWidget()._shell == shell


def test_auto_reveal_toggle_controls_explorer_sync(window, app_state, monkeypatch) -> None:
    root = Path(app_state.workspace.root)
    target = root / "reveal.py"
    target.write_text("x = 1\n", encoding="utf-8")
    calls: list[str] = []
    monkeypatch.setattr(window.explorer, "reveal_path", lambda p: calls.append(str(p)))
    window.editor_tabs.open_file(str(target))
    assert calls, "opening a file should auto-reveal it in the explorer"
    calls.clear()
    window._toggle_auto_reveal(False)
    window.editor_tabs.open_file(str(root / "other.py"))
    assert not calls
