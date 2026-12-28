"""Inline AI prompt, diff preview and small helper functions for the code editor."""
from __future__ import annotations

from pathlib import Path

from aura.core.lsp_client import language_id_for_path
from aura.ui.qt import (
    QFont,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    Qt,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.diff_view import UnifiedDiffHighlighter


class _InlinePromptBar(QWidget):
    """Cursor-style inline edit prompt, floating over the editor surface."""

    submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlinePromptBar")
        self.setFixedHeight(36)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 10, 4)
        row.setSpacing(8)
        key = QLabel("Ctrl+K")
        key.setObjectName("inlinePromptKey")
        row.addWidget(key)
        self.input = QLineEdit()
        self.input.setObjectName("inlinePromptInput")
        self.input.setPlaceholderText("Edit selection with AI\u2026  (Enter to run, Esc to cancel)")
        self.input.returnPressed.connect(self._submit)
        row.addWidget(self.input, 1)
        self.hide()

    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self.submitted.emit(text)
            self.input.clear()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)


class _InlineDiffPreview(QWidget):
    """In-place unified diff of the AI edit, with Accept / Reject."""

    accepted = Signal()
    rejected = Signal()

    def __init__(self, tokens: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlineDiffPreview")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 8)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(6)
        title = QLabel("AI edit")
        title.setObjectName("inlineDiffTitle")
        top.addWidget(title)
        top.addStretch(1)
        reject_btn = QPushButton("Reject")
        reject_btn.setObjectName("inlineRejectButton")
        reject_btn.clicked.connect(self.rejected.emit)
        top.addWidget(reject_btn)
        accept_btn = QPushButton("Accept")
        accept_btn.setObjectName("inlineAcceptButton")
        accept_btn.clicked.connect(self.accepted.emit)
        top.addWidget(accept_btn)
        lay.addLayout(top)
        self.diff_view = QPlainTextEdit()
        self.diff_view.setObjectName("inlineDiffView")
        self.diff_view.setReadOnly(True)
        self.diff_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.diff_view.setFixedHeight(190)
        mono = QFont("JetBrains Mono", 9)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.diff_view.setFont(mono)
        self._highlighter = UnifiedDiffHighlighter(self.diff_view.document(), tokens)
        lay.addWidget(self.diff_view)
        self.hide()

    def set_diff(self, diff_text: str) -> None:
        self.diff_view.setPlainText(diff_text)
        self._highlighter.rehighlight()

    def set_tokens(self, tokens: dict) -> None:
        self._highlighter.set_tokens(tokens)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Escape:
            self.rejected.emit()
            return
        super().keyPressEvent(event)


PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}

# File extension -> language id for LSP document sync.
def _language_id(path: str | Path) -> str | None:
    return language_id_for_path(path)


def _preserve_case(matched: str, replacement: str) -> str:
    """Mirror the matched text's letter case onto the replacement string."""
    if not matched or not replacement:
        return replacement
    if matched.isupper():
        return replacement.upper()
    if matched.islower():
        return replacement.lower()
    if matched[0].isupper() and (len(matched) < 2 or matched[1:].islower()):
        return replacement[:1].upper() + replacement[1:].lower()
    if matched[0].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def _monaco_language(path: str | Path) -> str:
    """Map a file to the Monaco language id used by the local bundle."""
    suffix = Path(path or "").suffix.lower()
    mapping = {
        ".py": "python",
        ".pyw": "python",
        ".pyi": "python",
        ".js": "javascript",
        ".mjs": "javascript",
        ".cjs": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".json": "json",
        ".jsonc": "json",
        ".md": "markdown",
        ".markdown": "markdown",
        ".html": "html",
        ".htm": "html",
        ".css": "css",
        ".scss": "scss",
        ".less": "less",
        ".xml": "xml",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".toml": "ini",
        ".ini": "ini",
        ".cfg": "ini",
        ".sh": "shell",
        ".bash": "shell",
        ".zsh": "shell",
        ".ps1": "powershell",
        ".bat": "bat",
        ".cmd": "bat",
        ".c": "c",
        ".h": "c",
        ".cpp": "cpp",
        ".cc": "cpp",
        ".cxx": "cpp",
        ".hpp": "cpp",
        ".cs": "csharp",
        ".java": "java",
        ".go": "go",
        ".rs": "rust",
        ".rb": "ruby",
        ".php": "php",
        ".sql": "sql",
        ".dockerfile": "dockerfile",
        ".lua": "lua",
        ".swift": "swift",
        ".kt": "kotlin",
        ".r": "r",
        ".dart": "dart",
    }
    if Path(path or "").name.lower() == "dockerfile":
        return "dockerfile"
    return mapping.get(suffix, "plaintext")
