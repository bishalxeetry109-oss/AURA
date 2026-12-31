"""Open Markdown Preview to the Side."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_markdown_preview_to_the_side(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    doc = tmp_path / "readme.md"
    doc.write_text("# Hello\n\nPreview me.\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.editor_tabs.open_file(str(doc))
    qapp.processEvents()
    win._open_markdown_preview_to_side()
    qapp.processEvents()
    assert win.editor_tabs_b.isVisible()
    current = win.editor_tabs_b.currentWidget()
    assert current is not None and current.objectName() == "markdownPreview"
    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
