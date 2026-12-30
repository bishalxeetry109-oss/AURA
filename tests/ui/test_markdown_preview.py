from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.editor_tabs import EditorTabs


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_markdown_preview_opens_and_refreshes_live(qapp, tmp_path: Path) -> None:
    target = tmp_path / "README.md"
    target.write_text("# KALI\n\nHello **world**\n", encoding="utf-8")
    tabs = EditorTabs()
    tabs._engine_mode = "native"
    editor = tabs.open_file(str(target))
    assert editor is not None
    preview = tabs.open_markdown_preview()
    assert preview is not None
    assert tabs.count() == 2
    assert "KALI" in preview.toPlainText()
    assert "Hello" in preview.toPlainText()
    assert tabs.tabText(tabs.indexOf(preview)).startswith("Preview ")
    editor.set_text("# Updated\n\nLive body\n")
    tabs._refresh_markdown_preview(editor)
    assert "Updated" in preview.toPlainText()
    reopened = tabs.open_markdown_preview()
    assert reopened is preview
    assert tabs.count() == 2
    tabs.close()
