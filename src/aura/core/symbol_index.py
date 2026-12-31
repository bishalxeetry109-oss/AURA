"""Local symbol index: AST/regex extraction into SQLite FTS5 + repo map.

Indexes class/function signatures with line ranges so the agent can jump
straight to a definition instead of burning tool calls on directory crawls.
Python uses the stdlib ``ast`` parser (exact ranges); other languages use
line-oriented declaration patterns. tree-sitter is used when both
``tree_sitter`` and ``tree_sitter_languages`` happen to be installed — it is
deliberately not a hard dependency (no Windows-ARM64 wheel guarantee).

Indexing is incremental: each file's SHA-256 is stored and unchanged files
are skipped, so a re-index after one save costs milliseconds.
"""
from __future__ import annotations

import ast
import hashlib
import os
import re
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

from aura.core.project_index import IGNORE_DIRS, _is_secret

MAX_SYMBOL_FILE_BYTES = 512_000
MAX_INDEX_FILES = 2500
SIGNATURE_MAX = 160

_LANG_BY_SUFFIX = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
    ".cs": "csharp",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".swift": "swift",
    ".rb": "ruby",
    ".php": "php",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
    ".scala": "scala",
    ".lua": "lua",
    ".dart": "dart",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS symbols (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_root TEXT NOT NULL,
    path TEXT NOT NULL,
    name TEXT NOT NULL,
    qualified TEXT NOT NULL,
    kind TEXT NOT NULL,
    language TEXT NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    signature TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    mtime_ns INTEGER NOT NULL DEFAULT 0,
    size INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_symbols_path ON symbols(project_root, path);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(project_root, name);
CREATE VIRTUAL TABLE IF NOT EXISTS symbols_fts USING fts5(
    name, qualified, signature, path,
    content='symbols', content_rowid='id'
);
CREATE TRIGGER IF NOT EXISTS symbols_ai AFTER INSERT ON symbols BEGIN
    INSERT INTO symbols_fts(rowid, name, qualified, signature, path)
    VALUES (new.id, new.name, new.qualified, new.signature, new.path);
END;
CREATE TRIGGER IF NOT EXISTS symbols_ad AFTER DELETE ON symbols BEGIN
    INSERT INTO symbols_fts(symbols_fts, rowid, name, qualified, signature, path)
    VALUES ('delete', old.id, old.name, old.qualified, old.signature, old.path);
END;
CREATE TRIGGER IF NOT EXISTS symbols_au AFTER UPDATE OF name, qualified, signature, path ON symbols BEGIN
    INSERT INTO symbols_fts(symbols_fts, rowid, name, qualified, signature, path)
    VALUES ('delete', old.id, old.name, old.qualified, old.signature, old.path);
    INSERT INTO symbols_fts(rowid, name, qualified, signature, path)
    VALUES (new.id, new.name, new.qualified, new.signature, new.path);
END;
"""


@dataclass(frozen=True)
class Symbol:
    name: str
    qualified: str
    kind: str
    language: str
    path: str
    line_start: int
    line_end: int
    signature: str


def _clip(text: str) -> str:
    clean = " ".join(text.split())
    return clean[:SIGNATURE_MAX] + ("…" if len(clean) > SIGNATURE_MAX else "")


def _extract_python(text: str, rel: str) -> list[Symbol]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    out: list[Symbol] = []

    def signature_for(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        try:
            args = ast.unparse(node.args)
        except Exception:
            args = "..."
        returns = ""
        if node.returns is not None:
            try:
                returns = f" -> {ast.unparse(node.returns)}"
            except Exception:
                returns = ""
        return _clip(f"{prefix} {node.name}({args}){returns}")

    def visit(node: ast.AST, scope: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                qualified = f"{scope}.{child.name}" if scope else child.name
                bases = ""
                if child.bases:
                    try:
                        bases = "(" + ", ".join(ast.unparse(b) for b in child.bases) + ")"
                    except Exception:
                        bases = ""
                out.append(Symbol(
                    name=child.name, qualified=qualified, kind="class", language="python",
                    path=rel, line_start=child.lineno,
                    line_end=getattr(child, "end_lineno", child.lineno) or child.lineno,
                    signature=_clip(f"class {child.name}{bases}"),
                ))
                visit(child, qualified)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualified = f"{scope}.{child.name}" if scope else child.name
                kind = "method" if scope else "function"
                out.append(Symbol(
                    name=child.name, qualified=qualified, kind=kind, language="python",
                    path=rel, line_start=child.lineno,
                    line_end=getattr(child, "end_lineno", child.lineno) or child.lineno,
                    signature=signature_for(child),
                ))
                visit(child, qualified)
            else:
                visit(child, scope)

    visit(tree, "")
    return out


_GENERIC_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("class", re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(?P<n>[A-Za-z_$][\w$]*)")),
    ("interface", re.compile(r"^\s*(?:export\s+)?interface\s+(?P<n>[A-Za-z_$][\w$]*)")),
    ("type", re.compile(r"^\s*(?:export\s+)?type\s+(?P<n>[A-Za-z_$][\w$]*)\s*(?:<[^>]+>)?\s*=")),
    ("function", re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s*\*?\s*(?P<n>[A-Za-z_$][\w$]*)\s*\(")),
    ("function", re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+(?P<n>[A-Za-z_][\w]*)\s*(?:<[^>]+>)?\s*\(")),
    ("function", re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?(?P<n>[A-Za-z_][\w]*)\s*\(")),
    (
        "function",
        re.compile(
            r"^\s*(?:public|private|protected|static|final|async|\s)+[\w<>\[\],\s]*?"
            r"\b(?P<n>[A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?:throws[^{;]+)?\{"
        ),
    ),
    ("struct", re.compile(r"^\s*(?:pub\s+)?struct\s+(?P<n>[A-Za-z_][\w]*)")),
    ("trait", re.compile(r"^\s*(?:pub\s+)?(?:trait|protocol)\s+(?P<n>[A-Za-z_][\w]*)")),
    ("enum", re.compile(r"^\s*(?:pub\s+)?enum\s+(?P<n>[A-Za-z_][\w]*)")),
    (
        "const",
        re.compile(
            r"^\s*(?:export\s+)?(?:const|let|var)\s+(?P<n>[A-Za-z_$][\w$]*)\s*="
            r"\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
        ),
    ),
    ("function", re.compile(r"^\s*def\s+(?P<n>[A-Za-z_][\w]*[!?=]?)\s*(?:\([^)]*\))?")),
    ("function", re.compile(r"^\s*fun\s+(?P<n>[A-Za-z_][\w]*)\s*\(")),
]


def _extract_generic(text: str, rel: str, language: str) -> list[Symbol]:
    lines = text.splitlines()
    found: list[tuple[int, str, str, str]] = []
    for lineno, line in enumerate(lines, 1):
        for kind, pattern in _GENERIC_PATTERNS:
            match = pattern.match(line)
            if match:
                found.append((lineno, match.group("n"), kind, _clip(line.strip())))
                break
    out: list[Symbol] = []
    for idx, (lineno, name, kind, signature) in enumerate(found):
        end = found[idx + 1][0] - 1 if idx + 1 < len(found) else len(lines)
        out.append(Symbol(
            name=name, qualified=name, kind=kind, language=language, path=rel,
            line_start=lineno, line_end=max(lineno, end), signature=signature,
        ))
    return out


def _extract_with_tree_sitter(text: str, rel: str, language: str) -> list[Symbol] | None:
    """Optional tree-sitter path; returns None when grammars are unavailable."""
    try:
        from tree_sitter import Language, Parser  # type: ignore[import-not-found]
        from tree_sitter_languages import get_parser  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        parser = Parser()
        parser.language = Language(get_parser(language).language)  # type: ignore[attr-defined]
        tree = parser.parse(text.encode("utf-8"))
    except Exception:
        return None

    kinds = {
        "class_definition": "class",
        "function_definition": "function",
        "function_declaration": "function",
        "method_definition": "method",
        "interface_declaration": "interface",
        "struct_declaration": "struct",
        "class_declaration": "class",
        "function_item": "function",
        "type_declaration": "type",
    }
    out: list[Symbol] = []

    def text_of(node) -> str:
        return text.encode("utf-8")[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    def name_of(node) -> str:
        child = node.child_by_field_name("name")
        return text_of(child).strip() if child is not None else ""

    def walk(node) -> None:
        if node.type in kinds:
            name = name_of(node)
            if name:
                first_line = text_of(node).splitlines()[0] if text_of(node) else ""
                out.append(Symbol(
                    name=name, qualified=name, kind=kinds[node.type], language=language,
                    path=rel, line_start=node.start_point[0] + 1, line_end=node.end_point[0] + 1,
                    signature=_clip(first_line.strip()),
                ))
        for child in node.children:
            walk(child)

    try:
        walk(tree.root_node)
    except Exception:
        return None
    return out or None


def extract_symbols(text: str, rel_path: str) -> list[Symbol]:
    suffix = Path(rel_path).suffix.lower()
    language = _LANG_BY_SUFFIX.get(suffix, "")
    if not language:
        return []
    ts_symbols = _extract_with_tree_sitter(text, rel_path, language)
    if ts_symbols is not None:
        return ts_symbols
    if language == "python":
        return _extract_python(text, rel_path)
    return _extract_generic(text, rel_path, language)


class SymbolIndex:
    """SQLite FTS5-backed symbol store with hash-incremental indexing."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript(_SCHEMA)
            self._ensure_stat_columns()
            self._conn.commit()

    def _ensure_stat_columns(self) -> None:
        """Add the mtime/size fast-path columns to an existing symbol database."""
        try:
            columns = {row[1] for row in self._conn.execute("PRAGMA table_info(symbols)")}
            for name in ("mtime_ns", "size"):
                if name not in columns:
                    self._conn.execute(
                        f"ALTER TABLE symbols ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0"
                    )
        except sqlite3.Error:
            pass

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def index_file(
        self,
        root: str | Path,
        path: str | Path,
        *,
        commit: bool = True,
    ) -> int:
        """Index one file; returns symbol count (0 = unchanged or skipped)."""
        base = Path(root).resolve()
        target = Path(path)
        if not target.is_absolute():
            target = base / target
        try:
            rel = target.resolve().relative_to(base).as_posix()
        except (OSError, ValueError):
            return 0
        if _is_secret(target.name) or target.suffix.lower() not in _LANG_BY_SUFFIX:
            return 0
        try:
            stat = target.stat()
        except OSError:
            return 0
        root_key = str(base)
        with self._lock:
            row = self._conn.execute(
                "SELECT file_hash, mtime_ns, size FROM symbols "
                "WHERE project_root=? AND path=? LIMIT 1",
                (root_key, rel),
            ).fetchone()
        # Fast path: unchanged mtime+size skips reading and hashing the file.
        if row is not None and row["mtime_ns"] == stat.st_mtime_ns and row["size"] == stat.st_size:
            return 0
        if stat.st_size > MAX_SYMBOL_FILE_BYTES:
            return 0
        try:
            data = target.read_bytes()
        except OSError:
            return 0
        if len(data) > MAX_SYMBOL_FILE_BYTES or b"\0" in data[:8192]:
            return 0
        file_hash = hashlib.sha256(data).hexdigest()
        with self._lock:
            if row is not None and row["file_hash"] == file_hash:
                self._conn.execute(
                    "UPDATE symbols SET mtime_ns=?, size=? WHERE project_root=? AND path=?",
                    (stat.st_mtime_ns, stat.st_size, root_key, rel),
                )
                if commit:
                    self._conn.commit()
                return 0
            self._conn.execute(
                "DELETE FROM symbols WHERE project_root=? AND path=?", (root_key, rel)
            )
            text = data.decode("utf-8", errors="replace")
            symbols = extract_symbols(text, rel)
            self._conn.executemany(
                "INSERT INTO symbols(project_root,path,name,qualified,kind,language,"
                "line_start,line_end,signature,file_hash,mtime_ns,size)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (root_key, s.path, s.name, s.qualified, s.kind, s.language,
                     s.line_start, s.line_end, s.signature, file_hash,
                     stat.st_mtime_ns, stat.st_size)
                    for s in symbols
                ],
            )
            # FTS stays in sync through the symbols_* triggers, so a single
            # file update never pays a full corpus rebuild.
            if commit:
                self._conn.commit()
        return len(symbols)

    def index_project(self, root: str | Path, *, max_files: int = MAX_INDEX_FILES) -> dict[str, int]:
        """Walk the project and index new/changed files only. Returns stats."""
        base = Path(root).resolve()
        indexed = 0
        scanned = 0
        if not base.is_dir():
            return {"files": 0, "symbols": 0, "changed": 0}
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
            for name in sorted(filenames):
                if scanned >= max_files:
                    break
                path = Path(dirpath) / name
                if path.suffix.lower() not in _LANG_BY_SUFFIX or _is_secret(name):
                    continue
                scanned += 1
                count = self.index_file(base, path, commit=False)
                if count:
                    indexed += 1
            if scanned >= max_files:
                break
        with self._lock:
            self._conn.commit()
            row = self._conn.execute(
                "SELECT COUNT(*) AS c FROM symbols WHERE project_root=?", (str(base),)
            ).fetchone()
            total = int(row["c"]) if row else 0
        return {"files": scanned, "symbols": total, "changed": indexed}

    def remove_file(self, root: str | Path, path: str | Path) -> int:
        """Drop a file's symbols (used when a file is deleted/moved)."""
        base = Path(root).resolve()
        target = Path(path)
        if not target.is_absolute():
            target = base / target
        try:
            rel = target.resolve().relative_to(base).as_posix()
        except (OSError, ValueError):
            return 0
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM symbols WHERE project_root=? AND path=?", (str(base), rel)
            )
            self._conn.commit()
        return cur.rowcount

    def merkle_diff(
        self,
        root: str | Path,
        *,
        max_files: int = MAX_INDEX_FILES,
    ) -> dict[str, list[str]]:
        """Compare the on-disk tree against the index (Merkle leaves).

        Returns ``{"changed": [rel paths], "deleted": [rel paths]}`` where
        changed = hash differs or new, deleted = indexed but gone on disk.
        Walks at most ``max_files`` entries (mirrors index_project).
        """
        base = Path(root).resolve()
        changed: list[str] = []
        deleted: list[str] = []
        scanned = 0
        if not base.is_dir():
            return {"changed": [], "deleted": []}
        with self._lock:
            indexed: dict[str, tuple[str, int, int]] = {
                r["path"]: (r["file_hash"], int(r["mtime_ns"] or 0), int(r["size"] or 0))
                for r in self._conn.execute(
                    "SELECT path, file_hash, mtime_ns, size FROM symbols"
                    " WHERE project_root=? GROUP BY path",
                    (str(base),),
                )
            }
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
            try:
                rel_dir = Path(dirpath).relative_to(base).as_posix()
            except ValueError:
                continue
            prefix = "" if rel_dir in ("", ".") else f"{rel_dir}/"
            for name in sorted(filenames):
                if scanned >= max_files:
                    break
                path = Path(dirpath) / name
                if path.suffix.lower() not in _LANG_BY_SUFFIX or _is_secret(name):
                    continue
                scanned += 1
                rel = f"{prefix}{name}"
                known = indexed.get(rel)
                if known is not None:
                    try:
                        stat = path.stat()
                    except OSError:
                        continue
                    if known[1] == stat.st_mtime_ns and known[2] == stat.st_size:
                        continue
                disk_hash = self.hash_file(path)
                if known is None:
                    if disk_hash:
                        changed.append(rel)
                elif disk_hash != known[0]:
                    changed.append(rel)
                else:
                    # Metadata-only drift (touch / chmod): re-run index_file so
                    # the stored mtime/size catch up without re-extracting.
                    changed.append(rel)
            if scanned >= max_files:
                break
        for rel, (file_hash, _mtime, _size) in indexed.items():
            if file_hash and not (base / rel).is_file():
                deleted.append(rel)
        return {"changed": changed, "deleted": deleted}

    def index_merkle(self, root: str | Path, *, max_files: int = MAX_INDEX_FILES) -> dict[str, int]:
        """Incremental re-index driven by the Merkle diff (watch/startup)."""
        diff = self.merkle_diff(root, max_files=max_files)
        base = Path(root).resolve()
        removed = 0
        relisted = 0
        for rel in diff["deleted"]:
            if self.remove_file(base, rel):
                removed += 1
        for rel in diff["changed"]:
            if self.index_file(base, rel):
                relisted += 1
        return {"changed": relisted, "deleted": removed}

    def hash_file(self, path: str | Path) -> str:
        """SHA-256 of a file's bytes; '' when unreadable (Merkle leaf)."""
        try:
            data = Path(path).read_bytes()
        except OSError:
            return ""
        return hashlib.sha256(data).hexdigest()

    def search(self, root: str | Path, query: str, limit: int = 25) -> list[Symbol]:
        tokens = [t for t in re.split(r"[^A-Za-z0-9_]+", query or "") if t]
        root_key = str(Path(root).resolve())
        with self._lock:
            if tokens:
                match = " OR ".join(f"{t.lower()}*" for t in tokens)
                try:
                    rows = self._conn.execute(
                        "SELECT s.* FROM symbols_fts f JOIN symbols s ON s.id=f.rowid"
                        " WHERE f MATCH ? AND s.project_root=?"
                        " ORDER BY bm25(symbols_fts) LIMIT ?",
                        (match, root_key, limit),
                    ).fetchall()
                except sqlite3.Error:
                    rows = []
                if rows:
                    return [_row_to_symbol(r) for r in rows]
                conditions = " OR ".join(
                    "(name LIKE ? OR qualified LIKE ? OR signature LIKE ?)" for _ in tokens
                )
                like_params = [f"%{t}%" for t in tokens for _ in range(3)]
                rows = self._conn.execute(
                    f"SELECT * FROM symbols WHERE project_root=? AND ({conditions})"
                    " ORDER BY path, line_start LIMIT ?",
                    (root_key, *like_params, limit),
                ).fetchall()
                return [_row_to_symbol(r) for r in rows]
            rows = self._conn.execute(
                "SELECT * FROM symbols WHERE project_root=? ORDER BY path, line_start LIMIT ?",
                (root_key, limit),
            ).fetchall()
            return [_row_to_symbol(r) for r in rows]

    def symbols_for_file(self, root: str | Path, rel_path: str) -> list[Symbol]:
        root_key = str(Path(root).resolve())
        rel = rel_path.replace("\\", "/")
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM symbols WHERE project_root=? AND path=? ORDER BY line_start",
                (root_key, rel),
            ).fetchall()
        return [_row_to_symbol(r) for r in rows]

    def repo_map(self, root: str | Path, query: str = "", limit: int = 25) -> str:
        """Compact signature list for prompt injection (stable sorted output)."""
        symbols = self.search(root, query, limit=limit)
        if not symbols:
            return ""
        ordered = sorted(symbols, key=lambda s: (s.path, s.line_start, s.qualified))
        lines = [
            f"- {s.path}:{s.line_start}-{s.line_end} {s.kind} {s.qualified} — {s.signature}"
            for s in ordered
        ]
        return "\n".join(lines)


def _row_to_symbol(row: sqlite3.Row) -> Symbol:
    return Symbol(
        name=row["name"], qualified=row["qualified"], kind=row["kind"],
        language=row["language"], path=row["path"],
        line_start=int(row["line_start"]), line_end=int(row["line_end"]),
        signature=row["signature"],
    )
