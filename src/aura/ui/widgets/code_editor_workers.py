"""Background hover worker and the line-number gutter for the editor."""
from __future__ import annotations

from typing import TYPE_CHECKING

from aura.ui.qt import QPoint, QThread, QWidget, Signal

if TYPE_CHECKING:
    from aura.ui.widgets.code_editor import CodeEditorWidget


class _HoverWorker(QThread):
    """Runs one LSP textDocument/hover request off the GUI thread."""

    done = Signal(str)

    def __init__(self, client, path: str, line: int, column: int, parent=None) -> None:
        super().__init__(parent)
        self._client = client
        self._path = path
        self._line = line
        self._column = column

    def run(self) -> None:  # noqa: N802
        text = ""
        try:
            result = self._client.hover(self._path, self._line, self._column, timeout=3.0)
            if isinstance(result, str):
                text = result
            elif isinstance(result, dict):
                contents = result.get("contents")
                if isinstance(contents, str):
                    text = contents
                elif isinstance(contents, dict):
                    text = str(contents.get("value") or "")
                elif isinstance(contents, list):
                    parts = []
                    for item in contents:
                        if isinstance(item, str):
                            parts.append(item)
                        elif isinstance(item, dict):
                            parts.append(str(item.get("value") or ""))
                    text = "\n".join(part for part in parts if part)
        except Exception:
            text = ""
        self.done.emit(text.strip())


class _GitBaselineWorker(QThread):
    """Fetches the HEAD version of a file off the GUI thread for the gutter."""

    done = Signal(str, bool, str)  # path, inside_repo, original text

    def __init__(self, path: str, workspace_root: str = "", parent=None) -> None:
        super().__init__(parent)
        self._path = path
        self._workspace_root = workspace_root

    def run(self) -> None:  # noqa: N802
        inside, original = False, ""
        try:
            from aura.core.git_gutter import git_original_for_file

            inside, original = git_original_for_file(self._path, self._workspace_root)
        except Exception:
            pass
        self.done.emit(self._path, bool(inside), str(original))


class _LineNumberArea(QWidget):
    def __init__(self, editor: CodeEditorWidget) -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):  # noqa: N802
        return self._editor.line_number_area_size()

    def paintEvent(self, event):  # noqa: N802
        self._editor.paint_line_numbers(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position() if hasattr(event, "position") else event.pos()
        block = self._editor.cursorForPosition(QPoint(0, int(pos.y()))).blockNumber()
        if 12 <= pos.x() <= 26:
            self._editor.toggle_fold(block)
            event.accept()
            return
        self._editor.breakpoint_clicked.emit(block + 1)
        event.accept()
