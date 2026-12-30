from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


class _FakeFormatClient:
    def formatting(self, path, *, tab_size=4, insert_spaces=True, timeout=10.0):
        return [
            {
                "range": {
                    "start": {"line": 0, "character": 0},
                    "end": {"line": 0, "character": 11},
                },
                "newText": "formatted()",
            }
        ]


def test_format_document_prefers_lsp_edits(qapp, tmp_path: Path) -> None:
    target = tmp_path / "app.py"
    target.write_text("unformatted\n", encoding="utf-8")
    editor = CodeEditor(str(target), engine="native")
    editor._lsp_client = _FakeFormatClient()
    assert editor.format_document() is True
    assert editor.text() == "formatted()\n"
    editor.close()
