"""Compare Active File with Clipboard."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_compare_active_file_with_clipboard(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.qt import QApplication

    doc = tmp_path / "demo.txt"
    doc.write_text("alpha\nbeta\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.editor_tabs.open_file(str(doc))
    qapp.processEvents()
    before = win.editor_tabs.count()

    clipboard = QApplication.clipboard()
    clipboard.setText("")
    win._compare_active_with_clipboard()
    assert "Clipboard is empty" in win.statusBar().currentMessage()

    clipboard.setText("alpha\ngamma\n")
    win._compare_active_with_clipboard()
    qapp.processEvents()
    assert win.editor_tabs.count() == before + 1
    titles = [win.editor_tabs.tabText(i) for i in range(win.editor_tabs.count())]
    assert any("Clipboard" in title for title in titles)
    clipboard.clear()
    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
