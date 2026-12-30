from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.lsp_edits import apply_text_edits
from aura.ui.qt import QApplication
from aura.ui.widgets.editor_tabs import EditorTabs


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_apply_text_edits_multiple_ranges() -> None:
    text = "one\ntwo\nthree\n"
    edits = [
        {"range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 3}}, "newText": "ONE"},
        {"range": {"start": {"line": 2, "character": 0}, "end": {"line": 2, "character": 0}}, "newText": "inserted\n"},
    ]
    assert apply_text_edits(text, edits) == "ONE\ntwo\ninserted\nthree\n"


class _FakeActionsClient:
    def __init__(self, target: Path) -> None:
        self._target = target

    def code_actions(self, path, line, column, timeout=4.0):
        return [
            {
                "title": "Add import os",
                "edit": {
                    "changes": {
                        self._target.as_uri(): [
                            {
                                "range": {
                                    "start": {"line": 0, "character": 0},
                                    "end": {"line": 0, "character": 0},
                                },
                                "newText": "import os\n",
                            }
                        ]
                    }
                },
            }
        ]


def test_editor_code_action_applies_workspace_edit(qapp, tmp_path: Path) -> None:
    target = tmp_path / "app.py"
    target.write_text("x = 1\n", encoding="utf-8")
    tabs = EditorTabs()
    tabs._engine_mode = "native"
    editor = tabs.open_file(str(target))
    assert editor is not None
    editor._lsp_client = _FakeActionsClient(target)
    actions = editor.code_actions(1, 1)
    assert actions and actions[0]["title"] == "Add import os"
    assert editor.apply_code_action(actions[0]) is True
    assert editor.text().startswith("import os\nx = 1")
    assert editor._dirty is True
    tabs.close()
