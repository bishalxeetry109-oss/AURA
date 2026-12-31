from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QMimeData, QUrl
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.editor_tabs import EditorTabs


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


class _FakeDropEvent:
    def __init__(self, mime: QMimeData) -> None:
        self._mime = mime
        self.accepted = False

    def mimeData(self):  # noqa: N802
        return self._mime

    def acceptProposedAction(self):  # noqa: N802
        self.accepted = True


def test_editor_widget_emits_dropped_file_paths(qapp, tmp_path: Path) -> None:
    target = tmp_path / "dropped.py"
    target.write_text("x = 1\n", encoding="utf-8")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(target))])
    event = _FakeDropEvent(mime)
    editor = CodeEditor(None, engine="native")
    seen = []
    editor.files_dropped.connect(seen.append)
    editor.editor.dropEvent(event)
    assert event.accepted
    assert seen == [[str(target)]]
    editor.close()


def test_editor_tabs_opens_dropped_files(qapp, tmp_path: Path) -> None:
    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    first.write_text("a = 1\n", encoding="utf-8")
    second.write_text("b = 2\n", encoding="utf-8")
    tabs = EditorTabs()
    tabs._engine_mode = "native"
    tabs._open_dropped_files([str(first), str(second), str(tmp_path / "missing.py")])
    assert tabs.count() == 2
    assert Path(tabs.widget(0).path) == first
    assert Path(tabs.widget(1).path) == second
    tabs.close()
