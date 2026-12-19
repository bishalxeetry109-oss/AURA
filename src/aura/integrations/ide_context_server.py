"""IDE-local MCP context server (stdio, newline-delimited JSON-RPC).

Gives the Kilo agent deterministic, IDE-native project context it cannot see
on its own: the workspace outline, stored project facts, bounded code search,
git status/diff and checkpoint metadata. All tool output is sorted and bounded
so repeated calls return byte-stable results — that keeps the model prompt
prefix cache-friendly.

Launched by Kilo as::

    python -m aura.integrations.ide_context_server --root /path/to/project

The root defaults to ``AURA_IDE_ROOT`` or the process working directory.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from aura.core.ripgrep_search import format_hits, ripgrep_search

MCP_PROTOCOL_VERSION = "2024-11-05"
_MAX_SEARCH_FILES = 400
_MAX_SEARCH_HITS = 50
_MAX_OUTPUT_CHARS = 60_000
_MAX_DIFF_CHARS = 200_000
_TEXT_SUFFIXES = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java", ".c", ".h",
    ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift", ".kt", ".kts", ".scala",
    ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".sql", ".html", ".css",
    ".scss", ".less", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".conf", ".xml", ".md", ".markdown", ".rst", ".txt", ".env.example",
    ".gitignore", ".dockerignore", ".editorconfig", ".lua", ".r", ".m",
    ".mm", ".vue", ".svelte", ".ex", ".exs", ".erl", ".hs", ".clj", ".fs",
    ".fsx", ".dart", ".groovy", ".gradle", ".make", ".mk", ".cmake", ".proto",
}
_MAX_FILE_BYTES = 512_000


def _log(message: str) -> None:
    print(f"[ide-context] {message}", file=sys.stderr, flush=True)


def _is_text_path(path: Path) -> bool:
    name = path.name.lower()
    if name in {"makefile", "dockerfile", "procfile", "license", "notice", "authors"}:
        return True
    suffix = path.suffix.lower()
    if suffix in _TEXT_SUFFIXES:
        return True
    # Extensionless or unusual files: treat short, NUL-free heads as text.
    try:
        if path.stat().st_size > _MAX_FILE_BYTES:
            return False
        with path.open("rb") as handle:
            head = handle.read(8192)
        return b"\0" not in head
    except OSError:
        return False


class IdeContext:
    """Workspace-scoped context provider shared by all tools."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self._symbol_index = None
        self._symbols_indexed_at = 0.0
        self._embedding_cache = None
        self._embeddings_indexed_at = 0.0

    # -- filesystem walk -------------------------------------------------
    def _iter_files(self, max_files: int = _MAX_SEARCH_FILES):
        from aura.core.project_index import IGNORE_DIRS, _is_secret

        count = 0
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
            base = Path(dirpath)
            for name in sorted(filenames):
                if count >= max_files:
                    return
                path = base / name
                try:
                    rel = path.resolve().relative_to(self.root).as_posix()
                except (OSError, ValueError):
                    continue
                if _is_secret(name):
                    continue
                count += 1
                yield path, rel

    def _read(self, path: Path, limit: int = _MAX_FILE_BYTES) -> str:
        try:
            data = path.read_bytes()
        except OSError:
            return ""
        if len(data) > limit or b"\0" in data[:8192]:
            return ""
        return data.decode("utf-8", errors="replace")

    # -- storage ---------------------------------------------------------
    def _storage(self):
        try:
            from aura.core.config import data_dir
            from aura.storage.db import Storage

            return Storage(data_dir() / "state.db")
        except Exception as exc:
            _log(f"storage unavailable: {exc}")
            return None

    def _facts(self) -> list[tuple[str, str, str]]:
        storage = self._storage()
        if storage is None:
            return []
        try:
            rows = storage.project_memory(str(self.root))
            return sorted(
                {(r.kind, r.content, r.source) for r in rows},
                key=lambda t: (t[0], t[1], t[2]),
            )
        except Exception as exc:
            _log(f"project_memory failed: {exc}")
            return []

    def _symbol_store(self):
        if self._symbol_index is None:
            try:
                from aura.core.config import data_dir
                from aura.core.symbol_index import SymbolIndex

                self._symbol_index = SymbolIndex(data_dir() / "symbols.db")
            except Exception as exc:
                _log(f"symbol index unavailable: {exc}")
                return None
        if time.monotonic() - self._symbols_indexed_at > 30.0:
            try:
                self._symbol_index.index_project(self.root)
            except Exception as exc:
                _log(f"symbol index build failed: {exc}")
                return None
            self._symbols_indexed_at = time.monotonic()
        return self._symbol_index

    def _embedding_store(self):
        if self._embedding_cache is None:
            try:
                from aura.core.config import AppConfig, data_dir
                from aura.core.embedding_cache import get_embedding_cache

                cfg = AppConfig()
                embed_model = ""
                try:
                    embed_model = cfg.ai.embed_model or ""
                except Exception:
                    embed_model = ""
                self._embedding_cache = get_embedding_cache(
                    self.root,
                    model=embed_model,
                    chunk_lines=getattr(cfg.ai, "embed_chunk_lines", 40) or 40,
                    data_dir=data_dir(),
                )
            except Exception as exc:
                _log(f"embedding cache unavailable: {exc}")
                return None
        if time.monotonic() - self._embeddings_indexed_at > 30.0:
            try:
                self._embedding_cache.index_project(self.root)
            except Exception as exc:
                _log(f"embedding index build failed: {exc}")
                return None
            self._embeddings_indexed_at = time.monotonic()
        return self._embedding_cache

    # -- tools -------------------------------------------------------------
    def symbol_search(self, query: str, limit: int = 25) -> str:
        index = self._symbol_store()
        if index is None:
            return "Error: symbol index unavailable."
        try:
            cap = max(1, min(int(limit), 50))
        except (TypeError, ValueError):
            cap = 25
        symbols = index.search(self.root, query or "", limit=cap)
        if not symbols:
            return f"No symbols matching {query!r}."
        lines = [
            f"{s.path}:{s.line_start}-{s.line_end} {s.kind} {s.qualified} — {s.signature}"
            for s in sorted(symbols, key=lambda s: (s.path, s.line_start))
        ]
        return "\n".join(lines)

    def repo_map(self, query: str = "", limit: int = 25) -> str:
        index = self._symbol_store()
        if index is None:
            return "Error: symbol index unavailable."
        try:
            cap = max(1, min(int(limit), 50))
        except (TypeError, ValueError):
            cap = 25
        text = index.repo_map(self.root, query or "", limit=cap)
        return text or "No symbols indexed for this project yet."

    def semantic_search(self, query: str, limit: int = 8, min_score: float = 0.0) -> str:
        cache = self._embedding_store()
        if cache is None:
            return "Error: embedding cache unavailable."
        try:
            cap = max(1, min(int(limit), 25))
            threshold = float(min_score or 0.0)
        except (TypeError, ValueError):
            cap, threshold = 8, 0.0
        hits = cache.search(self.root, query or "", limit=cap, min_score=threshold)
        if not hits:
            return f"No semantic matches for {query!r}. Try a different query or run an index build."
        lines = [
            f"{h.path}:{h.line_start}-{h.line_end} (score {h.score:.3f}) — {h.text[:160]}"
            for h in hits
        ]
        return "\n".join(lines)

    def preview_search_replace(self, path: str, patch: str) -> str:
        """Dry-run a SEARCH/REPLACE patch against a file; never writes."""
        if not path.strip():
            return "Error: 'path' is required."
        if not patch.strip():
            return "Error: 'patch' is required."
        target = (self.root / path).resolve()
        try:
            target.relative_to(self.root)
        except ValueError:
            return f"Error: path {path!r} is outside the workspace."
        if not target.is_file():
            return f"Error: file not found: {path}"
        content = self._read(target)
        if not content:
            return f"Error: could not read text file: {path}"
        from aura.core.fast_apply import apply_search_replace

        result = apply_search_replace(content, patch)
        if not result.ok:
            return f"Preview FAILED for {path} after {result.applied} block(s): {result.error}"
        import difflib

        diff = list(
            difflib.unified_diff(
                content.splitlines(keepends=True),
                result.content.splitlines(keepends=True),
                fromfile=path,
                tofile=path + " (patched)",
            )
        )
        preview = "".join(diff[:120])
        if len(diff) > 120:
            preview += f"... [{len(diff) - 120} more diff lines]\n"
        return f"Preview OK for {path}: {result.applied} block(s) via {result.match_kind}\n{preview}"

    def outline(self) -> str:
        from aura.core.project_index import LANGUAGE_BY_SUFFIX

        languages: dict[str, int] = {}
        top_dirs: dict[str, int] = {}
        manifests: list[str] = []
        file_count = 0
        for _path, rel in self._iter_files(max_files=5000):
            file_count += 1
            suffix = Path(rel).suffix.lower()
            lang = LANGUAGE_BY_SUFFIX.get(suffix)
            if lang:
                languages[lang] = languages.get(lang, 0) + 1
            parts = rel.split("/")
            if len(parts) > 1:
                top_dirs[parts[0]] = top_dirs.get(parts[0], 0) + 1
            if parts[-1] in {
                "pyproject.toml", "package.json", "Cargo.toml", "go.mod",
                "pom.xml", "requirements.txt", "composer.json", "Gemfile",
                "README.md",
            }:
                manifests.append(rel)
        lines = [
            f"root: {self.root}",
            f"files_scanned: {file_count}",
            "languages:",
        ]
        for lang, count in sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))[:10]:
            lines.append(f"  {lang}: {count}")
        lines.append("top_level_dirs:")
        for name, count in sorted(top_dirs.items(), key=lambda kv: (-kv[1], kv[0]))[:15]:
            lines.append(f"  {name}/: {count}")
        if manifests:
            lines.append("manifests_and_docs:")
            for rel in sorted(set(manifests)):
                lines.append(f"  {rel}")
        facts = self._facts()
        if facts:
            lines.append(f"stored_project_facts: {len(facts)} (see ide_project_facts)")
        return "\n".join(lines)

    def facts(self, query: str = "") -> str:
        facts = self._facts()
        if query.strip():
            tokens = [t for t in query.lower().split() if len(t) > 2]
            if tokens:
                def score(item: tuple[str, str, str]) -> int:
                    text = " ".join(item).lower()
                    return sum(1 for t in tokens if t in text)

                facts = sorted(facts, key=score, reverse=True)
                facts = [f for f in facts if score(f) > 0] or facts
        if not facts:
            return "No stored project facts. The IDE builds them via project memory scan."
        lines = [f"[{kind}] {content} ({source})" for kind, content, source in facts[:40]]
        return "\n".join(lines)

    def search(self, query: str, limit: int = 20) -> str:
        if not query.strip():
            return "Error: 'query' is required."
        try:
            cap = max(1, min(int(limit), _MAX_SEARCH_HITS))
        except (TypeError, ValueError):
            cap = 20
        hits = ripgrep_search(self.root, query, limit=cap, max_files=_MAX_SEARCH_FILES)
        if not hits:
            return f"No matches for {query!r}."
        out = format_hits(hits, query)
        if len(hits) > cap:
            out += f"\n[stopped at {cap} hits]"
        return out

    def git_status(self) -> str:
        try:
            from aura.integrations.git import GitAdapter
        except Exception as exc:
            return f"Error: git integration unavailable ({exc})"
        adapter = GitAdapter(self.root)
        try:
            if not adapter.is_repo():
                return f"{self.root} is not a git repository."
            status = adapter.status()
        except Exception as exc:
            return f"Error: {exc}"
        lines = [f"branch: {status.branch or '(detached)'}"]
        entries = sorted(
            status.entries,
            key=lambda e: (e.path, e.index_status, e.worktree_status),
        )
        if not entries:
            lines.append("working tree clean")
        for entry in entries[:100]:
            flag = f"{entry.index_status}{entry.worktree_status}".strip() or "??"
            rename = f" <- {entry.renamed_from}" if entry.renamed_from else ""
            lines.append(f"  {flag} {entry.path}{rename}")
        if len(entries) > 100:
            lines.append(f"  ... {len(entries) - 100} more")
        return "\n".join(lines)

    def git_diff(self, path: str = "", staged: bool = False) -> str:
        try:
            from aura.integrations.git import GitAdapter
        except Exception as exc:
            return f"Error: git integration unavailable ({exc})"
        adapter = GitAdapter(self.root)
        try:
            if not adapter.is_repo():
                return f"{self.root} is not a git repository."
            diff = adapter.diff(path or None, staged=bool(staged))
        except Exception as exc:
            return f"Error: {exc}"
        if not diff.strip():
            return "No diff."
        from aura.core.output_truncate import truncate_output

        return truncate_output(diff, max_lines=400, max_chars=_MAX_DIFF_CHARS)

    def checkpoints(self) -> str:
        try:
            from aura.storage.checkpoints import CheckpointManager
        except Exception as exc:
            return f"Error: checkpoint support unavailable ({exc})"
        try:
            manager = CheckpointManager()
            items = manager.list(self.root)[:25]
        except Exception as exc:
            return f"Error: {exc}"
        if not items:
            return "No checkpoints for this project."
        lines = []
        for cp in items:
            stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(cp.created_at))
            lines.append(f"{cp.id}  {stamp}  {cp.label}  ({len(cp.files)} files)")
        return "\n".join(lines)


_TOOLS: list[dict[str, Any]] = [
    {
        "name": "ide_project_outline",
        "description": (
            "Deterministic overview of the IDE workspace: file/language counts, "
            "top-level directories, manifests and stored-fact count. Read this "
            "first to orient in the project."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ide_project_facts",
        "description": (
            "Project facts remembered by the IDE (dependencies, commands, "
            "architecture notes, learned facts). Optional 'query' ranks them."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Optional ranking keywords"}},
        },
    },
    {
        "name": "ide_search_code",
        "description": (
            "Case-insensitive substring search across workspace text files. "
            "Returns path:line matches, capped for speed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Text to find"},
                "limit": {"type": "integer", "description": "Max hits (default 20, cap 50)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "ide_git_status",
        "description": "Current branch and porcelain status of the workspace git repo.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ide_git_diff",
        "description": "Unified diff for the workspace (optionally one path, staged or unstaged).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Optional repo-relative path"},
                "staged": {"type": "boolean", "description": "Diff the index instead of worktree"},
            },
        },
    },
    {
        "name": "ide_symbol_search",
        "description": (
            "FTS5 symbol search over the local AST index (classes, functions, "
            "methods with line ranges). Use this to find where something is "
            "defined instead of grepping the whole tree."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Symbol name or keywords"},
                "limit": {"type": "integer", "description": "Max hits (default 25, cap 50)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "ide_repo_map",
        "description": (
            "Compact signature map of the most relevant symbols for a query "
            "(path:lines kind name — signature). Cheap orientation in one call."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional ranking keywords"},
                "limit": {"type": "integer", "description": "Max symbols (default 25, cap 50)"},
            },
        },
    },
    {
        "name": "ide_preview_search_replace",
        "description": (
            "Dry-run a SEARCH/REPLACE patch against a workspace file and return "
            "a unified-diff preview (exact/normalized/fuzzy match). Never writes "
            "files; verify a patch here before applying it with your edit tool."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Workspace-relative file path"},
                "patch": {"type": "string", "description": "SEARCH/REPLACE block(s) text"},
            },
            "required": ["path", "patch"],
        },
    },
    {
        "name": "ide_semantic_search",
        "description": (
            "Hybrid semantic+keyword search over the local embedding cache (SQLite vectors "
            "and FTS5 keyword index). Fuses vector similarity with BM25 keyword ranks via "
            "reciprocal rank fusion, so paraphrases and exact identifiers both hit. "
            "Finds code by meaning ('where is the retry logic?') or exact token. "
            "Requires the cache to be indexed (index on first use). "
            "Returns top chunks with path:line and a normalized score in [0,1]."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural-language or keyword query"},
                "limit": {"type": "integer", "description": "Max results (default 8, cap 25)"},
                "min_score": {
                    "type": "number",
                    "description": "Min fused score in [0,1] (default 0.0)",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "ide_list_checkpoints",
        "description": "IDE checkpoints (pre-change snapshots) for this project, newest first.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

_TOOL_NAMES = {t["name"] for t in _TOOLS}


def _call_tool(ctx: IdeContext, name: str, arguments: dict[str, Any]) -> str:
    if name == "ide_project_outline":
        return ctx.outline()
    if name == "ide_project_facts":
        return ctx.facts(str(arguments.get("query") or ""))
    if name == "ide_search_code":
        return ctx.search(str(arguments.get("query") or ""), arguments.get("limit", 20))
    if name == "ide_git_status":
        return ctx.git_status()
    if name == "ide_git_diff":
        return ctx.git_diff(
            str(arguments.get("path") or ""), bool(arguments.get("staged", False))
        )
    if name == "ide_symbol_search":
        return ctx.symbol_search(str(arguments.get("query") or ""), arguments.get("limit", 25))
    if name == "ide_repo_map":
        return ctx.repo_map(str(arguments.get("query") or ""), arguments.get("limit", 25))
    if name == "ide_semantic_search":
        return ctx.semantic_search(
            str(arguments.get("query") or ""),
            arguments.get("limit", 8),
            float(arguments.get("min_score") or 0.0),
        )
    if name == "ide_preview_search_replace":
        return ctx.preview_search_replace(
            str(arguments.get("path") or ""), str(arguments.get("patch") or "")
        )
    if name == "ide_list_checkpoints":
        return ctx.checkpoints()
    return f"Error: unknown tool {name!r}"


def _result(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _dispatch(ctx: IdeContext, message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    if not isinstance(method, str):
        return None
    # Notifications (no id) never get a response.
    if request_id is None:
        return None
    params = message.get("params") or {}
    if not isinstance(params, dict):
        params = {}

    if method == "initialize":
        return _result(
            request_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "kali-ide-context", "version": "1.0.0"},
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": list(_TOOLS)})
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            arguments = {}
        if name not in _TOOL_NAMES:
            return _error(request_id, -32602, f"Unknown tool: {name}")
        try:
            text = _call_tool(ctx, name, arguments)
        except Exception as exc:  # tools must never crash the server
            _log(f"tool {name} failed: {exc}")
            text = f"Error: {type(exc).__name__}: {exc}"
            return _result(
                request_id,
                {"content": [{"type": "text", "text": text}], "isError": True},
            )
        if len(text) > _MAX_OUTPUT_CHARS:
            from aura.core.output_truncate import truncate_chars

            text = truncate_chars(text, _MAX_OUTPUT_CHARS)
        return _result(
            request_id,
            {"content": [{"type": "text", "text": text}], "isError": False},
        )
    if method in {"resources/list", "resources/templates/list", "prompts/list"}:
        key = method.split("/")[0]
        return _result(request_id, {key: []})
    return _error(request_id, -32601, f"Method not found: {method}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="KALI IDE context MCP server")
    parser.add_argument("--root", default="", help="Workspace root (default: cwd)")
    args = parser.parse_args(argv)
    root = Path(args.root or os.environ.get("AURA_IDE_ROOT") or os.getcwd())
    ctx = IdeContext(root)
    _log(f"serving context for {ctx.root}")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(message, dict):
            continue
        try:
            response = _dispatch(ctx, message)
        except Exception as exc:  # keep the server alive on any bug
            _log(f"dispatch failed: {exc}")
            response = _error(message.get("id"), -32603, f"Internal error: {exc}")
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
