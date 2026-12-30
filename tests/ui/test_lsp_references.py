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


class _FakeRefsClient:
    def __init__(self, target: Path) -> None:
        self._uri = target.as_uri()

    def references(self, path, line, column, timeout=4.0):
        assert line == 0 and column == 0
        return [
            {"uri": self._uri, "range": {"start": {"line": 2, "character": 4}}},
            {"uri": self._uri, "range": {"start": {"line": 6, "character": 0}}},
        ]


def test_editor_references_returns_normalized_locations(qapp, tmp_path: Path) -> None:
    target = tmp_path / "app.py"
    target.write_text("x = 1\n", encoding="utf-8")
    editor = CodeEditor(str(target), engine="native")
    editor._lsp_client = _FakeRefsClient(target)
    rows = editor.references(1, 1)
    assert len(rows) == 2
    assert Path(rows[0]["path"]) == target
    assert rows[0]["line"] == 3
    assert rows[0]["column"] == 5
    assert rows[1]["line"] == 7
    editor.close()
