"""Pygments-backed syntax highlighter for QPlainTextEdit.

QScintilla publishes no wheel for Python 3.13, so highlighting is implemented with
Qt's own QSyntaxHighlighter and Pygments' lexers (BSD-2-Clause).
"""
from __future__ import annotations

import re
from pathlib import Path

from aura.ui.qt import (
    QColor,
    QFont,
    QSyntaxHighlighter,
    QTextCharFormat,
)

try:
    from pygments.lexers import TextLexer, get_lexer_for_filename
    from pygments.util import ClassNotFound

    HAVE_PYGMENTS = True
except Exception:  # pragma: no cover - pygments is a hard dep, but stay defensive
    HAVE_PYGMENTS = False


# Default (dark) syntax palette, taken from the shared design tokens.
from aura.ui.theme.tokens import DARK as _DARK

TOKEN_COLORS: dict[str, str] = dict(_DARK["syntax"])
BRACKET_COLORS = ("#ffd700", "#da70d6", "#179fff", "#ff7b72", "#79c0ff", "#56d364")

# Pygments lexing runs on the GUI thread inside QSyntaxHighlighter, so huge
# documents and minified single-line files skip colouring instead of making
# typing lag. Bracket colouring still applies through the plain path below.
MAX_HIGHLIGHT_LINES = 4000
MAX_HIGHLIGHT_LINE_CHARS = 4000

# Suffix -> Pygments lexer alias, used as a fast path and for unknown extensions.
EXTENSION_ALIASES: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".json": "json",
    ".jsonc": "json",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".xml": "xml",
    ".md": "markdown",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "bash",
    ".ps1": "powershell",
    ".bat": "batch",
    ".cmd": "batch",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".java": "java",
    ".kt": "kotlin",
    ".rs": "rust",
    ".go": "go",
    ".rb": "ruby",
    ".php": "php",
    ".sql": "sql",
    ".lua": "lua",
    ".swift": "swift",
    ".dart": "dart",
    ".r": "r",
    ".ini": "ini",
    ".cfg": "ini",
    ".dockerfile": "docker",
}


_TOKEN_NAME_CACHE: dict[object, str] = {}
_BRACKET_RE = re.compile(r"[()\[\]{}]")
_LINE_TOKEN_LIMIT = 2048


def _short_token_name(token) -> str:
    """Convert Pygments Token.X.Y to 'X.Y'."""
    name = _TOKEN_NAME_CACHE.get(token)
    if name is None:
        raw = str(token)
        name = raw[len("Token.") :] if raw.startswith("Token.") else raw
        _TOKEN_NAME_CACHE[token] = name
    return name


def _resolve_color(token, colors: dict[str, str] | None = None) -> str | None:
    """Walk up the token hierarchy until a mapped colour is found."""
    palette = colors or TOKEN_COLORS
    while token is not None:
        name = _short_token_name(token)
        if name in palette:
            return palette[name]
        token = token.parent
    return None


class PygmentsHighlighter(QSyntaxHighlighter):
    """Applies Pygments token colours block by block."""

    def __init__(
        self, document, path: str | None = None, colors: dict[str, str] | None = None
    ) -> None:
        super().__init__(document)
        self._path = path
        self._lexer = self._make_lexer(path)
        self._font: QFont | None = None
        self._colors = dict(colors or TOKEN_COLORS)
        self._bracket_colors = True
        self._format_cache: dict[tuple[str, bool], QTextCharFormat] = {}
        self._line_token_cache: dict[str, list] = {}
        self._token_color_cache: dict[object, str | None] = {}

    # -- setup ---------------------------------------------------------
    def set_language(self, alias: str | None) -> None:
        """Override the lexer with a Pygments alias (None restores path detection)."""
        if not HAVE_PYGMENTS:
            return
        self._line_token_cache.clear()
        if not alias:
            self._lexer = self._make_lexer(self._path)
            self.rehighlight()
            return
        try:
            from pygments.lexers import get_lexer_by_name

            self._lexer = get_lexer_by_name(alias)
        except Exception:
            return
        self.rehighlight()

    def lexer_alias(self) -> str:
        if self._lexer is None:
            return ""
        alias = getattr(self._lexer, "alias", "")
        if alias:
            return str(alias)
        aliases = getattr(self._lexer, "aliases", None)
        if aliases:
            return str(aliases[0])
        return ""

    def _make_lexer(self, path: str | None):
        if not HAVE_PYGMENTS:
            return None
        if path:
            suffix = Path(path).suffix.lower()
            alias = EXTENSION_ALIASES.get(suffix)
            if alias:
                try:
                    from pygments.lexers import get_lexer_by_name

                    return get_lexer_by_name(alias, stripnl=False, ensurenl=False)
                except ClassNotFound:
                    pass
            try:
                return get_lexer_for_filename(Path(path).name, stripnl=False, ensurenl=False)
            except ClassNotFound:
                pass
        return TextLexer(stripnl=False, ensurenl=False)

    def set_path(self, path: str | None, *, rehighlight: bool = True) -> None:
        self._path = path
        self._lexer = self._make_lexer(path)
        self._line_token_cache.clear()
        if rehighlight:
            self.rehighlight()

    def set_font(self, font: QFont, *, rehighlight: bool = True) -> None:
        if self._font is not None and self._font == font:
            return
        self._font = QFont(font)
        self._format_cache.clear()
        if rehighlight:
            self.rehighlight()

    def set_colors(self, colors: dict[str, str], *, rehighlight: bool = True) -> None:
        new_colors = dict(colors)
        if new_colors == self._colors:
            return
        self._colors = new_colors
        self._format_cache.clear()
        self._token_color_cache.clear()
        if rehighlight:
            self.rehighlight()

    def set_bracket_colors(self, enabled: bool, *, rehighlight: bool = True) -> None:
        value = bool(enabled)
        if value == self._bracket_colors:
            return
        self._bracket_colors = value
        if rehighlight:
            self.rehighlight()

    def _format_for(self, color: str, italic: bool = False) -> QTextCharFormat:
        key = (color, italic)
        fmt = self._format_cache.get(key)
        if fmt is None:
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            if self._font is not None:
                fmt.setFont(self._font)
            if italic:
                fmt.setFontItalic(True)
            self._format_cache[key] = fmt
        return fmt

    # -- highlighting --------------------------------------------------
    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        if self._lexer is None:
            return
        doc = self.document()
        if doc is not None and doc.blockCount() > MAX_HIGHLIGHT_LINES:
            return
        if len(text) > MAX_HIGHLIGHT_LINE_CHARS:
            return
        previous_state = max(0, self.previousBlockState())
        if not text.strip():
            if self._bracket_colors:
                self.setCurrentBlockState(previous_state)
            return
        tokens = self._line_tokens(text)
        if tokens is None:
            return
        bracket_skip: set[int] = set()
        color_cache = self._token_color_cache
        for offset, token, value in tokens:
            if not value:
                continue
            short = _short_token_name(token)
            if (
                "String" in short or short.startswith("Comment")
            ) and ("(" in value or ")" in value or "[" in value or "]" in value or "{" in value or "}" in value):
                for idx, char in enumerate(value):
                    if char in "()[]{}":
                        bracket_skip.add(offset + idx)
            if token in color_cache:
                color = color_cache[token]
            else:
                color = _resolve_color(token, self._colors)
                color_cache[token] = color
            if color is None:
                continue
            italic = short in {"Comment", "String.Doc"} or short.startswith("Comment")
            self.setFormat(offset, len(value), self._format_for(color, italic))
        if not self._bracket_colors:
            return
        depth = previous_state
        for match in _BRACKET_RE.finditer(text):
            index = match.start()
            if index in bracket_skip:
                continue
            char = text[index]
            if char in ")]}":
                depth = max(0, depth - 1)
            color = BRACKET_COLORS[depth % len(BRACKET_COLORS)]
            self.setFormat(index, 1, self._format_for(color))
            if char in "([{":
                depth += 1
        self.setCurrentBlockState(depth)

    def _line_tokens(self, text: str):
        """Lex a line, caching the token list for repeated line contents."""
        cache = self._line_token_cache
        cached = cache.get(text)
        if cached is not None:
            return cached
        try:
            tokens = list(self._lexer.get_tokens_unprocessed(text))
        except Exception:
            return None
        if len(cache) >= _LINE_TOKEN_LIMIT:
            cache.clear()
        cache[text] = tokens
        return tokens
