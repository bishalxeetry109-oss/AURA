"""Inline Peek Definition card (Alt+F12).

A lightweight glass overlay anchored under the caret that previews the
definition source without leaving the current editor. Clicking Open (or the
preview) emits ``open_requested`` so the owner can navigate to the location.
"""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    Qt,
    QVBoxLayout,
    Signal,
)


class DefinitionPeek(QFrame):
    open_requested = Signal(str, int, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("definitionPeek")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._path = ""
        self._line = 1
        self._column = 1
        self._start_line = 1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        self.title_label = QLabel("")
        self.title_label.setObjectName("definitionPeekTitle")
        header.addWidget(self.title_label, 1)
        self.open_btn = QPushButton("Open")
        self.open_btn.setObjectName("definitionPeekOpen")
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_btn.clicked.connect(self._open)
        header.addWidget(self.open_btn)
        self.close_btn = QPushButton("\u2715")
        self.close_btn.setObjectName("definitionPeekClose")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip("Close peek (Esc)")
        self.close_btn.clicked.connect(self.hide)
        header.addWidget(self.close_btn)
        layout.addLayout(header)

        self.preview = QPlainTextEdit()
        self.preview.setObjectName("definitionPeekCode")
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self.preview, 1)

        self.hide()

    def show_definition(
        self, path: str, line: int, column: int, text: str, start_line: int = 1
    ) -> None:
        self._path = str(path)
        self._line = max(1, int(line))
        self._column = max(1, int(column))
        self._start_line = max(1, int(start_line))
        name = Path(self._path).name if self._path else "untitled"
        self.title_label.setText(f"Peek Definition \u2014 {name}:{self._line}")
        self.preview.setPlainText(text)
        self._highlight_target()
        self.show()
        self.raise_()
        self.setFocus(Qt.FocusReason.PopupFocusReason)

    def _highlight_target(self) -> None:
        block = self.preview.document().findBlockByNumber(
            max(0, self._line - self._start_line)
        )
        if not block.isValid():
            return
        cursor = self.preview.textCursor()
        cursor.setPosition(block.position())
        cursor.movePosition(
            cursor.MoveOperation.EndOfBlock, cursor.MoveMode.KeepAnchor
        )
        self.preview.setTextCursor(cursor)
        self.preview.ensureCursorVisible()

    def _open(self) -> None:
        self.hide()
        self.open_requested.emit(self._path, self._line, self._column)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)
