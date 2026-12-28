"""VS Code-style file/folder icons rendered from inline SVG.

Icons are Feather-style 24x24 stroke glyphs tinted per file type, matching
the muted palette used by the VS Code Seti icon theme. Everything is
cached so the tree delegate can ask for icons per row cheaply.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from aura.ui.qt import QByteArray, QIcon, QImage, QPainter, QPixmap, QRectF, Qt

try:
    from PySide6.QtSvg import QSvgRenderer  # type: ignore
except Exception:  # pragma: no cover - PyQt6 fallback
    try:
        from PyQt6.QtSvg import QSvgRenderer  # type: ignore
    except Exception:
        QSvgRenderer = None  # type: ignore

_SVG_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{color}" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round">{body}</svg>'
)

# -- glyph bodies ---------------------------------------------------------
_BODY_DOC = (
    '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
    '<polyline points="14 2 14 8 20 8"/>'
)
_BODY_CODE = (
    '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
    '<polyline points="14 2 14 8 20 8"/>'
    '<polyline points="10 13 8 15 10 17"/>'
    '<polyline points="14 13 16 15 14 17"/>'
)
_BODY_TEXT = (
    '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
    '<polyline points="14 2 14 8 20 8"/>'
    '<line x1="16" y1="13" x2="8" y2="13"/>'
    '<line x1="16" y1="17" x2="8" y2="17"/>'
    '<polyline points="10 9 9 9 8 9"/>'
)
_BODY_IMAGE = (
    '<rect x="3" y="3" width="18" height="18" rx="2" ry="2"/>'
    '<circle cx="8.5" cy="8.5" r="1.5"/>'
    '<polyline points="21 15 16 10 5 21"/>'
)
_BODY_ARCHIVE = (
    '<polyline points="21 8 21 21 3 21 3 8"/>'
    '<rect x="1" y="3" width="22" height="5"/>'
    '<line x1="10" y1="12" x2="14" y2="12"/>'
)
_BODY_DB = (
    '<ellipse cx="12" cy="5" rx="9" ry="3"/>'
    '<path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/>'
    '<path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>'
)
_BODY_TERM = (
    '<polyline points="4 17 10 11 4 5"/>'
    '<line x1="12" y1="19" x2="20" y2="19"/>'
)
_BODY_LOCK = (
    '<rect x="3" y="11" width="18" height="11" rx="2" ry="2"/>'
    '<path d="M7 11V7a5 5 0 0 1 10 0v4"/>'
)
_BODY_GIT = (
    '<line x1="6" y1="3" x2="6" y2="15"/>'
    '<circle cx="18" cy="6" r="3"/>'
    '<circle cx="6" cy="18" r="3"/>'
    '<path d="M18 9a9 9 0 0 1-9 9"/>'
)
_BODY_BOX = (
    '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/>'
    '<polyline points="3.27 6.96 12 12.01 20.73 6.96"/>'
    '<line x1="12" y1="22.08" x2="12" y2="12"/>'
)
_BODY_FOLDER_CLOSED = (
    '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>'
)
_BODY_FOLDER_OPEN = (
    '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2v1"/>'
    '<polyline points="2 9 2 13 22 13 22 9"/>'
)
_BODY_GEAR = (
    '<circle cx="12" cy="12" r="3"/>'
    '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/>'
)

_FOLDER_COLOR = "#8b949e"
_FOLDER_OPEN_COLOR = "#a5b0bd"
_DEFAULT_FILE_COLOR = "#8b949e"

# -- action-bar glyphs (name -> (body,)) ----------------------------------
_UI_BODIES: dict[str, str] = {
    "new_file": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
        '<polyline points="14 2 14 8 20 8"/>'
        '<line x1="12" y1="18" x2="12" y2="12"/>'
        '<line x1="9" y1="15" x2="15" y2="15"/>'
    ),
    "new_folder": (
        '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>'
        '<line x1="12" y1="11" x2="12" y2="17"/>'
        '<line x1="9" y1="14" x2="15" y2="14"/>'
    ),
    "expand_all": '<polyline points="7 13 12 18 17 13"/><polyline points="7 6 12 11 17 6"/>',
    "collapse_all": '<polyline points="7 11 12 6 17 11"/><polyline points="7 18 12 13 17 18"/>',
    "refresh": (
        '<polyline points="23 4 23 10 17 10"/>'
        '<polyline points="1 20 1 14 7 14"/>'
        '<path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>'
    ),
    "open_folder": _BODY_FOLDER_CLOSED,
    "terminal": _BODY_TERM,
    "plus": '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "play": '<polygon points="5 3 19 12 5 21 5 3"/>',
    "extensions": (
        '<rect x="3" y="3" width="7" height="7" rx="1"/>'
        '<rect x="14" y="3" width="7" height="7" rx="1"/>'
        '<rect x="14" y="14" width="7" height="7" rx="1"/>'
        '<rect x="3" y="14" width="7" height="7" rx="1"/>'
    ),
    "close": (
        '<line x1="18" y1="6" x2="6" y2="18"/>'
        '<line x1="6" y1="6" x2="18" y2="18"/>'
    ),
    "switch_branch": (
        '<polyline points="17 1 21 5 17 9"/>'
        '<path d="M3 11V9a4 4 0 0 1 4-4h14"/>'
        '<polyline points="7 23 3 19 7 15"/>'
        '<path d="M21 13v2a4 4 0 0 1-4 4H3"/>'
    ),
    "download": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="7 10 12 15 17 10"/>'
        '<line x1="12" y1="15" x2="12" y2="3"/>'
    ),
    "arrow_down": '<line x1="12" y1="5" x2="12" y2="19"/><polyline points="19 12 12 19 5 12"/>',
    "arrow_up": '<line x1="12" y1="19" x2="12" y2="5"/><polyline points="5 12 12 5 19 12"/>',
    "git_branch": _BODY_GIT,
    "commit": (
        '<circle cx="12" cy="12" r="4"/>'
        '<line x1="1.05" y1="12" x2="7" y2="12"/>'
        '<line x1="17.01" y1="12" x2="22.96" y2="12"/>'
    ),
    "search": '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    "panel": (
        '<rect x="3" y="3" width="18" height="18" rx="2"/>'
        '<line x1="3" y1="15" x2="21" y2="15"/>'
    ),
    "more": (
        '<circle cx="5" cy="12" r="1.5"/>'
        '<circle cx="12" cy="12" r="1.5"/>'
        '<circle cx="19" cy="12" r="1.5"/>'
    ),
    "output": (
        '<line x1="8" y1="6" x2="21" y2="6"/>'
        '<line x1="8" y1="12" x2="21" y2="12"/>'
        '<line x1="8" y1="18" x2="21" y2="18"/>'
        '<line x1="3" y1="6" x2="3.01" y2="6"/>'
        '<line x1="3" y1="12" x2="3.01" y2="12"/>'
        '<line x1="3" y1="18" x2="3.01" y2="18"/>'
    ),
    "menu": (
        '<line x1="3" y1="6" x2="21" y2="6"/>'
        '<line x1="3" y1="12" x2="21" y2="12"/>'
        '<line x1="3" y1="18" x2="21" y2="18"/>'
    ),
    "expand": (
        '<polyline points="15 3 21 3 21 9"/>'
        '<polyline points="9 21 3 21 3 15"/>'
        '<line x1="21" y1="3" x2="14" y2="10"/>'
        '<line x1="3" y1="21" x2="10" y2="14"/>'
    ),
    "send": (
        '<line x1="22" y1="2" x2="11" y2="13"/>'
        '<polygon points="22 2 15 22 11 13 2 9 22 2"/>'
    ),
    "plan": (
        '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>'
        '<rect x="8" y="2" width="8" height="4" rx="1" ry="1"/>'
        '<path d="M9 12.5l2 2 4-4.5"/>'
    ),
    "activity": '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    "settings": _BODY_GEAR,
    "file": _BODY_DOC,
    "chat": (
        '<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 '
        '8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 '
        '8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/>'
    ),
    # Agent chat (speech bubble with typing dots) for the dock rail.
    "agent": (
        '<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 '
        '8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 '
        '8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/>'
        '<line x1="8.5" y1="11.5" x2="8.51" y2="11.5"/>'
        '<line x1="12" y1="11.5" x2="12.01" y2="11.5"/>'
        '<line x1="15.5" y1="11.5" x2="15.51" y2="11.5"/>'
    ),
    # Explorer sidebar (panel-left) for the dock rail.
    "explorer": (
        '<rect x="3" y="3" width="18" height="18" rx="2"/>'
        '<line x1="9" y1="3" x2="9" y2="21"/>'
    ),
    "models": (
        '<rect x="4" y="4" width="16" height="16" rx="2"/>'
        '<rect x="9" y="9" width="6" height="6"/>'
        '<line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/>'
        '<line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/>'
        '<line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/>'
        '<line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/>'
    ),
    "history": (
        '<circle cx="12" cy="12" r="10"/>'
        '<polyline points="12 6 12 12 16 14"/>'
    ),
    "theme": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "save": (
        '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>'
        '<polyline points="17 21 17 13 7 13 7 21"/>'
        '<polyline points="7 3 7 8 15 8"/>'
    ),
    "check": '<polyline points="20 6 9 17 4 12"/>',
    "circle": '<circle cx="12" cy="12" r="9"/>',
    "folder": '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
    "info": (
        '<circle cx="12" cy="12" r="10"/>'
        '<line x1="12" y1="16" x2="12" y2="12"/>'
        '<line x1="12" y1="8" x2="12.01" y2="8"/>'
    ),
    "alert": (
        '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3'
        'L13.71 3.86a2 2 0 0 0-3.42 0z"/>'
        '<line x1="12" y1="9" x2="12" y2="13"/>'
        '<line x1="12" y1="17" x2="12.01" y2="17"/>'
    ),
    "trash": (
        '<polyline points="3 6 5 6 21 6"/>'
        '<path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>'
        '<line x1="10" y1="11" x2="10" y2="17"/><line x1="14" y1="11" x2="14" y2="17"/>'
    ),
    "upload": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="17 8 12 3 7 8"/>'
        '<line x1="12" y1="3" x2="12" y2="15"/>'
    ),
    "chevron_right": '<polyline points="9 18 15 12 9 6"/>',
    "chevron_down": '<polyline points="6 9 12 15 18 9"/>',
    "split": (
        '<rect x="3" y="4" width="18" height="16" rx="2"/>'
        '<line x1="12" y1="4" x2="12" y2="20"/>'
    ),
    "unified": (
        '<rect x="3" y="4" width="18" height="16" rx="2"/>'
        '<line x1="3" y1="9" x2="21" y2="9"/>'
        '<line x1="3" y1="15" x2="21" y2="15"/>'
    ),
}

# -- extension -> (body, color) -------------------------------------------
_DOC_EXTS = {
    ".txt", ".log", ".rst", ".adoc", ".tex", ".org", ".ipynb",
}
_CODE_EXTS = {
    ".py", ".pyi", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx",
    ".vue", ".svelte", ".astro", ".go", ".rs", ".java", ".kt", ".kts",
    ".scala", ".groovy", ".gradle", ".c", ".h", ".cpp", ".cc", ".cxx",
    ".hpp", ".hh", ".hxx", ".cs", ".rb", ".php", ".swift", ".m",
    ".dart", ".lua", ".r", ".jl", ".ex", ".exs", ".erl", ".hrl",
    ".hs", ".lhs", ".ml", ".mli", ".clj", ".cljs", ".elm", ".zig",
    ".nim", ".cr", ".pl", ".pm", ".t", ".mm", ".proto", ".graphql",
    ".gql", ".tf", ".hcl", ".sol", ".vy", ".move",
}
_TEXT_EXTS = {".md", ".markdown", ".mdx"}
_IMAGE_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
    ".bmp", ".tiff", ".tif", ".avif", ".heic",
}
_ARCHIVE_EXTS = {
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar",
    ".jar", ".war", ".ear", ".apk", ".dmg", ".iso",
}
_DATA_EXTS = {".json", ".jsonc", ".json5", ".ndjson"}
_CONFIG_EXTS = {".ini", ".cfg", ".conf", ".properties", ".editorconfig"}
_SHELL_EXTS = {".sh", ".bash", ".zsh", ".fish"}
_PS_EXTS = {".ps1", ".psm1", ".psd1"}
_SQL_EXTS = {".sql", ".psql", ".db", ".sqlite", ".sqlite3"}
_DOC_OFFICE_EXTS = {".doc", ".docx", ".odt", ".rtf", ".pages"}
_SHEET_EXTS = {".xls", ".xlsx", ".ods", ".csv", ".tsv"}
_SLIDE_EXTS = {".ppt", ".pptx", ".odp", ".key"}
_PDF_EXTS = {".pdf"}
_LOCK_EXTS = {".lock"}

# VS Code-ish per-language colors (Seti/Material palette approximations).
_EXT_COLORS: dict[str, str] = {}
for _ext, _color in {
    ".py": "#3572A5", ".pyi": "#3572A5",
    ".js": "#f1e05a", ".mjs": "#f1e05a", ".cjs": "#f1e05a",
    ".jsx": "#61dafb", ".ts": "#3178c6", ".tsx": "#3178c6",
    ".vue": "#41b883", ".svelte": "#ff3e00", ".astro": "#ff5a03",
    ".go": "#00ADD8", ".rs": "#dea584", ".java": "#b07219",
    ".kt": "#A97BFF", ".kts": "#A97BFF", ".scala": "#c22d40",
    ".groovy": "#4298b8", ".gradle": "#4298b8",
    ".c": "#a8b9cc", ".h": "#a8b9cc",
    ".cpp": "#f34b7d", ".cc": "#f34b7d", ".cxx": "#f34b7d",
    ".hpp": "#f34b7d", ".hh": "#f34b7d", ".hxx": "#f34b7d",
    ".cs": "#178600", ".rb": "#701516", ".php": "#4F5D95",
    ".swift": "#F05138", ".m": "#f1e05a", ".dart": "#00B4AB",
    ".lua": "#000080", ".r": "#198CE7", ".jl": "#a270ba",
    ".ex": "#6e4a7e", ".exs": "#6e4a7e", ".erl": "#B83998",
    ".hrl": "#B83998", ".hs": "#5e5086", ".lhs": "#5e5086",
    ".ml": "#ef7a08", ".mli": "#ef7a08", ".clj": "#db5855",
    ".cljs": "#db5855", ".elm": "#60B5CC", ".zig": "#ec915c",
    ".nim": "#f5c04e", ".cr": "#e8b93e", ".pl": "#0298c3",
    ".pm": "#0298c3", ".t": "#0298c3", ".mm": "#f1e05a",
    ".proto": "#42a5f5", ".graphql": "#e535ab", ".gql": "#e535ab",
    ".tf": "#844fba", ".hcl": "#844fba", ".sol": "#aa6746",
    ".vy": "#17c1a2", ".move": "#86C0EF",
    ".md": "#519aba", ".markdown": "#519aba", ".mdx": "#519aba",
    ".yaml": "#cb171e", ".yml": "#cb171e", ".toml": "#9c4221",
    ".xml": "#f89820", ".xsl": "#f89820",
    ".json": "#cbcb41", ".jsonc": "#cbcb41", ".json5": "#cbcb41",
    ".ndjson": "#cbcb41",
    ".html": "#e34c26", ".htm": "#e34c26",
    ".css": "#a074c4", ".scss": "#c6538c", ".sass": "#c6538c",
    ".less": "#1d5fbf",
    ".sh": "#89e051", ".bash": "#89e051", ".zsh": "#89e051",
    ".fish": "#4eaa25", ".ps1": "#4273c8", ".psm1": "#4273c8",
    ".psd1": "#4273c8",
    ".sql": "#e38c00", ".psql": "#e38c00", ".db": "#e38c00",
    ".sqlite": "#e38c00", ".sqlite3": "#e38c00",
    ".ini": "#6e7681", ".cfg": "#6e7681", ".conf": "#6e7681",
    ".properties": "#6e7681", ".editorconfig": "#6e7681",
    ".lock": "#6e7681",
    ".png": "#a074c4", ".jpg": "#a074c4", ".jpeg": "#a074c4",
    ".gif": "#a074c4", ".svg": "#a074c4", ".webp": "#a074c4",
    ".ico": "#a074c4", ".bmp": "#a074c4", ".tiff": "#a074c4",
    ".tif": "#a074c4", ".avif": "#a074c4", ".heic": "#a074c4",
    ".zip": "#b08968", ".tar": "#b08968", ".gz": "#b08968",
    ".tgz": "#b08968", ".bz2": "#b08968", ".xz": "#b08968",
    ".7z": "#b08968", ".rar": "#b08968", ".jar": "#b08968",
    ".war": "#b08968", ".ear": "#b08968", ".apk": "#b08968",
    ".dmg": "#b08968", ".iso": "#b08968",
    ".pdf": "#e53935",
    ".doc": "#2b579a", ".docx": "#2b579a", ".odt": "#2b579a",
    ".rtf": "#2b579a", ".pages": "#2b579a",
    ".xls": "#217346", ".xlsx": "#217346", ".ods": "#217346",
    ".csv": "#217346", ".tsv": "#217346",
    ".ppt": "#d24726", ".pptx": "#d24726", ".odp": "#d24726",
    ".key": "#d24726",
    ".txt": "#8b949e", ".log": "#8b949e", ".rst": "#519aba",
    ".adoc": "#519aba", ".tex": "#519aba", ".org": "#519aba",
    ".ipynb": "#f37726",
}.items():
    _EXT_COLORS[_ext] = _color

# Filenames (lowercased) with dedicated icons.
_SPECIAL_FILES: dict[str, tuple[str, str]] = {
    ".gitignore": (_BODY_GIT, "#f14e32"),
    ".gitattributes": (_BODY_GIT, "#f14e32"),
    ".gitmodules": (_BODY_GIT, "#f14e32"),
    ".gitkeep": (_BODY_GIT, "#f14e32"),
    ".dockerignore": (_BODY_BOX, "#2496ed"),
    "dockerfile": (_BODY_BOX, "#2496ed"),
    "docker-compose.yml": (_BODY_BOX, "#2496ed"),
    "docker-compose.yaml": (_BODY_BOX, "#2496ed"),
    "makefile": (_BODY_GEAR, "#4273c8"),
    "gnumakefile": (_BODY_GEAR, "#4273c8"),
    "license": (_BODY_TEXT, "#6e7681"),
    "licence": (_BODY_TEXT, "#6e7681"),
    "copying": (_BODY_TEXT, "#6e7681"),
    "changelog": (_BODY_TEXT, "#6e7681"),
    "changes": (_BODY_TEXT, "#6e7681"),
    "news": (_BODY_TEXT, "#6e7681"),
    "authors": (_BODY_TEXT, "#6e7681"),
    "contributors": (_BODY_TEXT, "#6e7681"),
    "readme": (_BODY_TEXT, "#519aba"),
    ".env": (_BODY_LOCK, "#6e7681"),
}


def _render_icon(body: str, color: str, size: int = 22) -> QIcon:
    if QSvgRenderer is None:
        return QIcon()
    svg = _SVG_TEMPLATE.replace("{color}", color).replace("{body}", body)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        return QIcon()
    px = size * 2
    image = QImage(px, px, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, px, px))
    painter.end()
    return QIcon(QPixmap.fromImage(image))


@lru_cache(maxsize=1024)
def _cached_icon(body: str, color: str, size: int) -> QIcon:
    return _render_icon(body, color, size)


def folder_icon(expanded: bool = False, size: int = 22) -> QIcon:
    """Folder glyph; ``expanded`` picks the open-folder variant."""
    if expanded:
        return _cached_icon(_BODY_FOLDER_OPEN, _FOLDER_OPEN_COLOR, size)
    return _cached_icon(_BODY_FOLDER_CLOSED, _FOLDER_COLOR, size)


def file_icon(path: str, size: int = 22) -> QIcon:
    """VS Code-style icon for a file path (extension + special names)."""
    p = Path(path)
    name = p.name.lower()
    if name in _SPECIAL_FILES:
        body, color = _SPECIAL_FILES[name]
        return _cached_icon(body, color, size)
    if name.startswith(".env.") or name.startswith(".env-"):
        return _cached_icon(_BODY_LOCK, "#6e7681", size)
    ext = p.suffix.lower()
    color = _EXT_COLORS.get(ext)
    if ext in _IMAGE_EXTS:
        body = _BODY_IMAGE
    elif ext in _ARCHIVE_EXTS:
        body = _BODY_ARCHIVE
    elif ext in _SQL_EXTS:
        body = _BODY_DB
    elif ext in _SHELL_EXTS:
        body = _BODY_TERM
    elif ext in _PS_EXTS:
        body = _BODY_TERM
    elif ext in _LOCK_EXTS:
        body = _BODY_LOCK
    elif ext in _TEXT_EXTS:
        body = _BODY_TEXT
    elif ext in (_PDF_EXTS | _DOC_OFFICE_EXTS):
        body = _BODY_TEXT
    elif ext in (_SHEET_EXTS | _SLIDE_EXTS):
        body = _BODY_TEXT
    elif ext in _DOC_EXTS:
        body = _BODY_DOC
    elif ext in (_DATA_EXTS | _CONFIG_EXTS):
        body = _BODY_DOC
    elif ext in _CODE_EXTS:
        body = _BODY_CODE
    else:
        body = _BODY_DOC
        color = color or _DEFAULT_FILE_COLOR
    return _cached_icon(body, color or _DEFAULT_FILE_COLOR, size)


def ui_icon(name: str, color: str = "#8b8e96", size: int = 22) -> QIcon:
    """Named action-bar icon (new_file, new_folder, expand_all, ...)."""
    body = _UI_BODIES.get(name)
    if body is None:
        return QIcon()
    return _cached_icon(body, color, size)
