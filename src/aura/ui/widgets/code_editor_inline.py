"""Small helper functions for the code editor."""
from __future__ import annotations

from pathlib import Path

from aura.core.lsp_client import language_id_for_path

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
