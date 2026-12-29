"""Semantic embedding cache: local SQLite vector store over code chunks.

Indexes code chunks (symbol-aware when the symbol index is available, else
line-based) with embeddings and supports cosine-nearest-neighbour search so
"where is the retry logic?" resolves in one query instead of a grep loop.

Embeddings come from one of two backends, chosen by config:
  - Ollama ``/api/embed`` with ``embed_model`` (real semantics; requires the
    model pulled locally).
  - A deterministic local embedder (BLAKE2b-seeded random projection over token
    n-grams) with no dependencies and no model. Lower fidelity than a real
    embedding model but useful offline and stable across runs, so the cache is
    still incremental and testable.

Storage: SQLite table ``embeddings`` keyed by (root, file, chunk_idx) with the
file hash for incremental reindexing and the vector stored as a BLOB of float32.
Pure Python + stdlib (sqlite3, hashlib, array) plus optional numpy if present.
"""
from __future__ import annotations

import functools
import hashlib
import math
import os
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

from aura.core.project_index import IGNORE_DIRS, _is_secret
from aura.core.symbol_index import _LANG_BY_SUFFIX

MAX_EMBED_FILE_BYTES = 1_000_000
MAX_CHUNKS_PER_FILE = 500
EMBEDDING_DIM = 256
# Bumped when the local hash projection changes so stale vectors re-index.
_LOCAL_HASH_MODEL = "local-hash-v2"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_root TEXT NOT NULL,
    path TEXT NOT NULL,
    chunk_idx INTEGER NOT NULL,
    file_hash TEXT NOT NULL,
    model TEXT NOT NULL,
    dim INTEGER NOT NULL,
    text TEXT NOT NULL,
    vector BLOB NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL DEFAULT 0,
    size INTEGER NOT NULL DEFAULT 0,
    UNIQUE(project_root, path, chunk_idx)
);
CREATE INDEX IF NOT EXISTS idx_emb_path ON embeddings(project_root, path);
CREATE VIRTUAL TABLE IF NOT EXISTS embeddings_fts USING fts5(text, content='embeddings', content_rowid='id');
"""


@dataclass(frozen=True)
class EmbeddingHit:
    path: str
    line_start: int
    line_end: int
    text: str
    score: float


# -- embedder backends ------------------------------------------------------
def _tokenize(text: str) -> list[str]:
    # Split on non-alphanumeric so snake_case/camelCase sub-tokens match.
    import re

    return [t for t in re.split(r"[^a-zA-Z0-9]+", text.lower()) if t]


# Common English words carry almost no retrieval signal and their FTS prefix
# queries (`"the"*`, `"how"*`, ...) match a large share of the corpus, forcing
# FTS5 to score thousands of rows on every prompt. Drop them before matching.
_KEYWORD_STOPWORDS = frozenset(
    {
        "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is",
        "are", "was", "were", "be", "been", "being", "it", "its", "this",
        "that", "these", "those", "with", "as", "by", "at", "from", "into",
        "about", "how", "why", "what", "when", "where", "which", "who",
        "does", "do", "did", "can", "could", "should", "would", "will",
        "i", "you", "we", "they", "he", "she", "my", "our", "your", "their",
    }
)


def _keyword_terms(query: str) -> list[str]:
    terms = [t for t in _tokenize(query) if len(t) > 1]
    salient = [t for t in terms if t not in _KEYWORD_STOPWORDS]
    return salient or terms


_NP_READY: bool | None = None
_NP = None


def _numpy_module():
    """Import numpy lazily; it is an optional speedup, never a dependency."""
    global _NP_READY, _NP
    if _NP_READY is None:
        try:
            import numpy as _np
        except Exception:
            _np = None
        _NP = _np
        _NP_READY = True
    return _NP


@functools.lru_cache(maxsize=65536)
def _gram_projection(gram: str, dim: int) -> tuple[tuple[int, float], ...]:
    """Project one n-gram onto 12 signed dimensions (cached across chunks)."""
    state = int.from_bytes(
        hashlib.blake2b(gram.encode("utf-8", "replace"), digest_size=24).digest(), "big"
    )
    out: list[tuple[int, float]] = []
    for _ in range(12):
        state, idx = divmod(state, dim)
        state, sign = divmod(state, 2)
        out.append((idx, 1.0 if sign else -1.0))
    return tuple(out)


def _hash_embed(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic bag-of-n-grams sparse projection (no deps).

    Unigrams, bigrams and trigrams are each projected onto a fixed number of
    dimensions via BLAKE2b-seeded random signs. More nonzeros per gram and
    trigrams reduce the cancellation that plagues very sparse embeddings, so
    related code gets a clearly positive cosine.
    """
    tokens = _tokenize(text)
    if not tokens:
        return [0.0] * dim
    grams: list[str] = []
    grams.extend(tokens)
    grams.extend(a + " " + b for a, b in zip(tokens, tokens[1:], strict=False))
    grams.extend(
        a + " " + b + " " + c
        for a, b, c in zip(tokens, tokens[1:], tokens[2:], strict=False)
    )
    vec = [0.0] * dim
    for gram in grams:
        for idx, sign in _gram_projection(gram, dim):
            vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _blob(vec: list[float]) -> bytes:
    import array

    arr = array.array("d", vec)
    return arr.tobytes()


def _unblob(blob: bytes, dim: int) -> list[float]:
    import array

    arr = array.array("d")
    arr.frombytes(blob)
    return list(arr)[:dim]


class EmbeddingCache:
    """SQLite-backed semantic index with incremental, hash-driven updates."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        model: str = "",
        chunk_lines: int = 40,
        dim: int = EMBEDDING_DIM,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.model = model or _LOCAL_HASH_MODEL
        self.chunk_lines = max(5, chunk_lines)
        self.dim = dim
        self._lock = threading.Lock()
        # WAL + a real busy timeout: this store is opened from the context
        # server, index workers and tests at once, and the default rollback
        # journal fails fast with "database is locked".
        self._conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=30000")
            self._conn.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.Error:
            pass
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._ensure_stat_columns()
            self._conn.commit()

    def _ensure_stat_columns(self) -> None:
        """Add the mtime/size fast-path columns to an existing index database."""
        try:
            columns = {row[1] for row in self._conn.execute("PRAGMA table_info(embeddings)")}
            for name in ("mtime_ns", "size"):
                if name not in columns:
                    self._conn.execute(
                        f"ALTER TABLE embeddings ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0"
                    )
        except sqlite3.Error:
            pass

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- chunking ----------------------------------------------------------
    def _chunk_file(self, text: str, rel: str) -> list[tuple[int, int, int, str]]:
        """Return (chunk_idx, line_start, line_end, text) for each chunk."""
        lines = text.splitlines()
        if not lines:
            return []
        chunks: list[tuple[int, int, str]] = []
        step = max(1, self.chunk_lines - 5)  # small overlap
        start = 0
        idx = 0
        while start < len(lines) and idx < MAX_CHUNKS_PER_FILE:
            end = min(len(lines), start + self.chunk_lines)
            body = "\n".join(lines[start:end])
            if body.strip():
                chunks.append((idx, start + 1, end, body))
            idx += 1
            start += step
        # Re-index with chunk_idx as stored separately; return list of tuples
        # (chunk_idx, line_start, line_end, text).
        return [(c[0], c[1], c[2], c[3]) for c in chunks]

    # -- embedding backend -------------------------------------------------
    async def _aembed(self, texts: list[str]) -> list[list[float]] | None:
        if not self.model or self.model.startswith("local-hash"):
            return None
        try:
            from aura.ai.providers.ollama import OllamaProvider

            provider = OllamaProvider()
            vectors = await provider.embed(self.model, texts)
            if vectors and len(vectors) == len(texts):
                return vectors
        except Exception:
            return None
        return None

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        """Embed via Ollama when configured (blocking, short) else hash embedder."""
        if self.model and not self.model.startswith("local-hash"):
            try:
                import asyncio

                vectors = asyncio.run(
                    asyncio.wait_for(self._aembed(texts), timeout=8.0)
                )
                if vectors:
                    return vectors
            except Exception:
                pass
        return [_hash_embed(t, self.dim) for t in texts]

    # -- indexing ----------------------------------------------------------
    def index_file(
        self,
        root: str | Path,
        path: str | Path,
        *,
        rebuild_fts: bool = True,
        commit: bool = True,
    ) -> int:
        """Index (or re-index) one file. Returns chunk count added/changed."""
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
        # Fast path: unchanged mtime+size skips reading and hashing the file.
        with self._lock:
            row = self._conn.execute(
                "SELECT file_hash, model, mtime_ns, size FROM embeddings "
                "WHERE project_root=? AND path=? LIMIT 1",
                (root_key, rel),
            ).fetchone()
        if (
            row is not None
            and row["model"] == self.model
            and row["mtime_ns"] == stat.st_mtime_ns
            and row["size"] == stat.st_size
        ):
            return 0
        if stat.st_size > MAX_EMBED_FILE_BYTES:
            return 0
        try:
            data = target.read_bytes()
        except OSError:
            return 0
        if len(data) > MAX_EMBED_FILE_BYTES or b"\0" in data[:8192]:
            return 0
        file_hash = hashlib.sha256(data).hexdigest()
        # Only chunk and embed when the file hash or model changed for this path.
        if row is not None and row["file_hash"] == file_hash and row["model"] == self.model:
            with self._lock:
                self._conn.execute(
                    "UPDATE embeddings SET mtime_ns=?, size=? WHERE project_root=? AND path=?",
                    (stat.st_mtime_ns, stat.st_size, root_key, rel),
                )
                if commit:
                    self._conn.commit()
            return 0
        text = data.decode("utf-8", errors="replace")
        chunks = self._chunk_file(text, rel)
        if not chunks:
            return 0
        with self._lock:
            # Delete stale chunks for this file, then insert fresh ones.
            self._conn.execute(
                "DELETE FROM embeddings WHERE project_root=? AND path=?", (root_key, rel)
            )
            texts = [c[3] for c in chunks]
            vectors = self._embed_sync(texts)
            rows = []
            for (idx, line_start, line_end, body), vec in zip(chunks, vectors, strict=False):
                rows.append(
                    (
                        root_key,
                        rel,
                        idx,
                        file_hash,
                        self.model,
                        len(vec),
                        body,
                        _blob(vec),
                        line_start,
                        line_end,
                        stat.st_mtime_ns,
                        stat.st_size,
                    )
                )
            self._conn.executemany(
                "INSERT INTO embeddings(project_root,path,chunk_idx,file_hash,model,dim,"
                "text,vector,line_start,line_end,mtime_ns,size)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
            if rebuild_fts:
                self._conn.execute(
                    "INSERT INTO embeddings_fts(embeddings_fts) VALUES('rebuild')"
                )
            if commit:
                self._conn.commit()
        return len(rows)

    def index_project(self, root: str | Path, *, max_files: int = 2500) -> dict[str, int]:
        base = Path(root).resolve()
        if not base.is_dir():
            return {"files": 0, "chunks": 0, "changed": 0}
        changed = 0
        chunks = 0
        scanned = 0
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
            for name in sorted(filenames):
                if scanned >= max_files:
                    break
                path = Path(dirpath) / name
                if path.suffix.lower() not in _LANG_BY_SUFFIX or _is_secret(name):
                    continue
                scanned += 1
                n = self.index_file(base, path, rebuild_fts=False, commit=False)
                if n:
                    changed += 1
                    chunks += n
            if scanned >= max_files:
                break
        with self._lock:
            if changed:
                self._conn.execute(
                    "INSERT INTO embeddings_fts(embeddings_fts) VALUES('rebuild')"
                )
            self._conn.commit()
        return {"files": scanned, "chunks": chunks, "changed": changed}

    # -- search ------------------------------------------------------------
    def _fts5_keyword_hits(
        self, base: str, query: str, *, limit: int
    ) -> list[tuple[int, float]]:
        """BM25-ish keyword ranking via FTS5; returns (rowid, rank_score)."""
        # Build an FTS5 query from the user's terms (quoted, OR'd) so a single
        # missing keyword doesn't zero the whole result.
        terms = _keyword_terms(query)
        if not terms:
            return []
        match = " OR ".join(f'"{t}"*' for t in terms[:32])
        try:
            # A JOIN keeps SQLite on its FTS index + primary-key lookup path.
            # The equivalent ``rowid IN (SELECT ... WHERE project_root=?)``
            # filter makes the planner score the whole FTS corpus and was
            # measured ~80x slower on a 6k-chunk workspace.
            rows = self._conn.execute(
                "SELECT e.id AS rowid, bm25(embeddings_fts) AS bm"
                " FROM embeddings_fts"
                " JOIN embeddings e ON e.id = embeddings_fts.rowid"
                " WHERE embeddings_fts MATCH ? AND e.project_root=?"
                " ORDER BY bm LIMIT ?",
                (match, base, max(1, limit) * 4),
            ).fetchall()
        except sqlite3.Error:
            return []
        scored: list[tuple[int, float]] = []
        for r in rows:
            # bm25 is negative; lower (more negative) = better. Normalize to [0,1].
            scored.append((int(r["rowid"]), -float(r["bm"])))
        return scored[:limit]

    def _vector_scores(
        self, base: str, query_vec: list[float]
    ) -> list[tuple[int, float]]:
        """Cosine of every chunk against the query vector; (id, score)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, vector, dim FROM embeddings WHERE project_root=?",
                (base,),
            ).fetchall()
        np = _numpy_module()
        if np is not None and rows:
            try:
                dim = len(query_vec)
                ids: list[int] = []
                vectors = []
                for r in rows:
                    if int(r["dim"]) != dim:
                        continue
                    vec = np.frombuffer(r["vector"], dtype=np.float64)
                    if vec.size != dim:
                        continue
                    ids.append(int(r["id"]))
                    vectors.append(vec)
                if not ids:
                    return []
                matrix = np.vstack(vectors)
                query = np.asarray(query_vec, dtype=np.float64)
                norms = np.linalg.norm(matrix, axis=1)
                qnorm = float(np.linalg.norm(query)) or 1.0
                denom = np.where(norms > 0, norms, 1.0) * qnorm
                scores = (matrix @ query) / denom
                return [
                    (rid, float(score))
                    for rid, score in zip(ids, scores.tolist(), strict=True)
                ]
            except Exception:
                pass  # fall through to the pure-Python implementation
        scored: list[tuple[int, float]] = []
        for r in rows:
            dim = int(r["dim"])
            if dim != len(query_vec):
                continue
            vec = _unblob(r["vector"], dim)
            scored.append((int(r["id"]), _cosine(query_vec, vec)))
        return scored

    def _rows_by_id(self, base: str, ids: set[int]) -> dict[int, sqlite3.Row]:
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT id, path, line_start, line_end, text FROM embeddings"
                f" WHERE project_root=? AND id IN ({placeholders})",
                (base, *ids),
            ).fetchall()
        return {int(r["id"]): r for r in rows}

    def search(
        self,
        root: str | Path,
        query: str,
        *,
        limit: int = 10,
        min_score: float = 0.0,
        hybrid: bool = True,
        rrf_k: int = 60,
    ) -> list[EmbeddingHit]:
        """Hybrid semantic+keyword search.

        When ``hybrid`` is True, results from the vector (semantic) channel and
        the FTS5 (keyword) channel are fused with Reciprocal Rank Fusion (RRF,
        k=60): a chunk ranked highly in both channels beats one ranked highly
        in just one, which recovers exact matches the weaker hash embedder
        misses while keeping paraphrases. ``hybrid=False`` restores pure
        vector (semantic) behavior. Each hit exposes a normalized ``score`` in
        [0, 1] derived from its RRF contribution so ``min_score`` still works.
        """
        base = str(Path(root).resolve())
        if not query or not query.strip():
            return []
        # Semantic channel.
        query_vec = _hash_embed(query, self.dim)
        if self.model and self.model != "local-hash":
            embedded = self._embed_sync([query])
            if embedded:
                query_vec = embedded[0]
        vec_scores = self._vector_scores(base, query_vec)
        vec_scores.sort(key=lambda t: t[1], reverse=True)
        vec_top = vec_scores[: max(1, limit) * 3]
        # Keyword channel (only when hybrid; FTS5 also needs a usable match).
        kw_top: list[tuple[int, float]] = []
        if hybrid:
            kw_top = self._fts5_keyword_hits(base, query, limit=max(1, limit) * 3)

        # Reciprocal Rank Fusion: sum 1/(k + rank) over channels per item id.
        fused: dict[int, float] = {}
        for rank, (_id, _score) in enumerate(vec_top, start=1):
            fused[_id] = fused.get(_id, 0.0) + 1.0 / (rrf_k + rank)
        for rank, (_id, _score) in enumerate(kw_top, start=1):
            fused[_id] = fused.get(_id, 0.0) + 1.0 / (rrf_k + rank)

        if not fused:
            # Fall back to pure vector ranking if no fused candidates (e.g. FTS
            # disabled/no token match) so search still works.
            if not vec_top:
                return []
            fused = {_id: 1.0 / (rrf_k + rank) for rank, (_id, _s) in enumerate(vec_top, start=1)}

        rows = self._rows_by_id(base, set(fused))
        # Normalize RRF scores to [0,1] for min_score semantics.
        max_fused = max(fused.values()) or 1.0
        hits: list[EmbeddingHit] = []
        for _id, fused_score in fused.items():
            row = rows.get(_id)
            if row is None:
                continue
            score = fused_score / max_fused
            if score < min_score:
                continue
            hits.append(
                EmbeddingHit(
                    path=str(row["path"]),
                    line_start=int(row["line_start"]),
                    line_end=int(row["line_end"]),
                    text=str(row["text"]),
                    score=score,
                )
            )
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[: max(1, limit)]

    def search_semantic(
        self,
        root: str | Path,
        query: str,
        *,
        limit: int = 10,
        min_score: float = 0.0,
    ) -> list[EmbeddingHit]:
        """Pure vector (semantic) search; equivalent to search(hybrid=False)."""
        return self.search(
            root, query, limit=limit, min_score=min_score, hybrid=False
        )

    def repo_map_snippet(self, root: str | Path, query: str, *, limit: int = 10) -> str:
        """Compact 'path:lines — text' lines for prompt injection."""
        hits = self.search(root, query, limit=limit)
        if not hits:
            return ""
        return "\n".join(f"{h.path}:{h.line_start}-{h.line_end} — {h.text[:120]}" for h in hits)


def get_embedding_cache(
    root: str | Path,
    *,
    model: str = "",
    chunk_lines: int = 40,
    data_dir: str | Path | None = None,
) -> EmbeddingCache:
    """Per-process cached embedding store for ``root`` (reuses one connection)."""
    global _EMB_CACHE
    key = str(Path(root).resolve())
    if data_dir is not None:
        db = Path(data_dir) / "embeddings.db"
    else:
        db = Path(os.environ.get("AURA_DATA_DIR", "")) / "embeddings.db" if os.environ.get(
            "AURA_DATA_DIR"
        ) else Path.home() / ".aura" / "embeddings.db"
    with _EMB_LOCK:
        existing = _EMB_CACHE.get(key)
        if existing is not None and existing.model == (model or _LOCAL_HASH_MODEL):
            return existing
        cache = EmbeddingCache(db, model=model or _LOCAL_HASH_MODEL, chunk_lines=chunk_lines)
        _EMB_CACHE[key] = cache
        return cache


_EMB_LOCK = threading.Lock()
_EMB_CACHE: dict[str, EmbeddingCache] = {}
