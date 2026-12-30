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


class _FakeRenameClient:
    def __init__(self, targets: list[Path]) -> None:
        self._targets = targets

    def rename(self, path, line, column, new_name, timeout=4.0):
        assert new_name == "beta"
        return {
            "changes": {
                target.as_uri(): [
                    {
                        "range": {
                            "start": {"line": 0, "character": 0},
                            "end": {"line": 0, "character": 5},
                        },
                        "newText": new_name,
                    }
                ]
                for target in self._targets
            }
        }


def test_lsp_rename_applies_to_all_open_files(qapp, tmp_path: Path) -> None:
    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    first.write_text("alpha = 1\n", encoding="utf-8")
    second.write_text("alpha = 2\n", encoding="utf-8")
    tabs = EditorTabs()
    tabs._engine_mode = "native"
    editor_a = tabs.open_file(str(first))
    editor_b = tabs.open_file(str(second))
    assert editor_a is not None and editor_b is not None
    editor_a._lsp_client = _FakeRenameClient([first, second])
    edit = editor_a.lsp_rename(1, 1, "beta")
    assert isinstance(edit, dict)
    assert editor_a.apply_code_action({"edit": edit}) is True
    assert editor_a.text().startswith("beta = 1")
    assert editor_b.text().startswith("beta = 2")
    tabs.close()
