import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor, _HoverWorker


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


class _FakeClient:
    def hover(self, path, line, column, timeout=3.0):
        assert line == 2 and column == 4
        return {"contents": {"value": "int | None"}}


def test_lsp_hover_worker_extracts_contents(qapp) -> None:
    worker = _HoverWorker(_FakeClient(), "app.py", 2, 4)
    seen: list[str] = []
    worker.done.connect(seen.append)
    worker.run()
    assert seen == ["int | None"]


def test_editor_hover_tooltip_helper(qapp) -> None:
    editor = CodeEditor(None, engine="native")
    editor.editor.show_hover_tooltip("Docs text")
    assert editor.editor._hover_tooltip_key == "lsp"
    editor.close()
