"""Select for Compare / Compare with Selected."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_compare_requires_a_selected_source(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    target = tmp_path / "b.txt"
    target.write_text("beta\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win._select_for_compare("")
    win._compare_with_selected(str(target))
    qapp.processEvents()
    assert "Select a file for compare first" in win.statusBar().currentMessage()
    win.close()


def test_compare_two_files_opens_a_diff_tab(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    first = tmp_path / "a.txt"
    second = tmp_path / "b.txt"
    third = tmp_path / "c.txt"
    first.write_text("alpha\nbeta\n", encoding="utf-8")
    second.write_text("alpha\ngamma\n", encoding="utf-8")
    third.write_text("alpha\nbeta\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    before = win.editor_tabs.count()

    win._select_for_compare(str(first))
    assert win._compare_path == str(first)
    win._compare_with_selected(str(second))
    qapp.processEvents()
    assert win.editor_tabs.count() == before + 1
    titles = [win.editor_tabs.tabText(i) for i in range(win.editor_tabs.count())]
    assert any("a.txt" in title and "b.txt" in title for title in titles)
    assert win._compare_path is None

    # Identical files still open a clean "No differences" compare tab.
    win._select_for_compare(str(first))
    win._compare_with_selected(str(third))
    qapp.processEvents()
    assert win.editor_tabs.count() == before + 2
    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
