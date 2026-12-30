import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QTextCursor
from aura.ui.widgets.code_editor import CodeEditor


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _select_all(editor):
    cursor = editor.editor.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    editor.editor.setTextCursor(cursor)


@pytest.mark.parametrize(
    ("source", "method", "expected"),
    [
        ("helloWorld again", "transform_snake_case", "hello_world_again"),
        ("helloWorld again", "transform_kebab_case", "hello-world-again"),
        ("hello_world again", "transform_camel_case", "helloWorldAgain"),
        ("hello_world again", "transform_pascal_case", "HelloWorldAgain"),
    ],
)
def test_case_transforms(qapp, source, method, expected):
    editor = CodeEditor(None, engine="native")
    editor.set_text(source)
    _select_all(editor)
    assert getattr(editor, method)() is True
    assert editor.text() == expected
    editor.close()
