"""In-memory virtual file overlay: apply edits in RAM before touching disk.

Agent edits are staged in memory first so diff previews, LSP checks, and
rollbacks happen instantly with zero disk I/O. The overlay is flushed to disk
only when the user explicitly accepts a change, and reverted by simply dropping
the in-memory copy (the file on disk is never modified until then).

This is the pure-logic core (no Qt); the chat panel / editor wiring decides
when to flush or discard. Guarded against path escapes outside the project root
and preserves the original bytes so flush is faithful (including non-UTF8 via
byte-level fallback).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path


class OverlayError(Exception):
    """Raised for invalid overlay operations (path escape, missing file)."""


@dataclass(frozen=True)
class OverlayEntry:
    rel_path: str
    original: bytes | None  # None when the file did not exist (created)
    current: bytes


class VirtualFileOverlay:
    """RAM-first file overlay for a single project root."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self._entries: dict[str, OverlayEntry] = {}

    # -- path safety -------------------------------------------------------
    def _resolve(self, rel_path: str) -> Path:
        if not rel_path:
            raise OverlayError("Empty path")
        candidate = (self.root / rel_path).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError:
            raise OverlayError(f"Path escapes project root: {rel_path}") from None
        return candidate

    def _rel(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.root).as_posix()
        except ValueError:
            raise OverlayError(f"Path is outside project root: {path}") from None

    # -- read-through ------------------------------------------------------
    def read_bytes(self, rel_path: str) -> bytes:
        """Current bytes: overlay content if staged, else disk."""
        path = self._resolve(rel_path)
        entry = self._entries.get(self._rel(path))
        if entry is not None:
            return entry.current
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise OverlayError(f"File not found: {rel_path}") from None

    def read_text(self, rel_path: str) -> str:
        return self.read_bytes(rel_path).decode("utf-8", errors="replace")

    def exists(self, rel_path: str) -> bool:
        path = self._resolve(rel_path)
        if self._rel(path) in self._entries:
            return True
        return path.exists()

    # -- stage (RAM) -------------------------------------------------------
    def stage(self, rel_path: str, content: bytes | str) -> OverlayEntry:
        """Stage content in memory. Captures the original on first write.

        If the file does not exist yet, ``original`` is None (created file).
        """
        path = self._resolve(rel_path)
        rel = self._rel(path)
        data = content.encode("utf-8") if isinstance(content, str) else bytes(content)
        if rel not in self._entries:
            try:
                original = path.read_bytes()
            except FileNotFoundError:
                original = None
            self._entries[rel] = OverlayEntry(rel_path=rel, original=original, current=data)
        else:
            existing = self._entries[rel]
            self._entries[rel] = OverlayEntry(rel_path=rel, original=existing.original, current=data)
        return self._entries[rel]

    def stage_text(self, rel_path: str, text: str) -> OverlayEntry:
        return self.stage(rel_path, text.encode("utf-8"))

    # -- discard (rollback) ------------------------------------------------
    def discard(self, rel_path: str) -> bool:
        """Drop the staged copy; disk is untouched. Returns True if staged."""
        path = self._resolve(rel_path)
        return self._entries.pop(self._rel(path), None) is not None

    # -- flush (accept) ----------------------------------------------------
    def flush(self, rel_path: str) -> bool:
        """Commit staged content to disk and drop it from the overlay.

        After a flush the disk is authoritative: the entry is removed, so a
        later re-stage captures the flushed bytes as its original.
        """
        path = self._resolve(rel_path)
        rel = self._rel(path)
        entry = self._entries.get(rel)
        if entry is None:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(entry.current)
        self._entries.pop(rel, None)
        return True

    def original_bytes(self, rel_path: str) -> bytes | None:
        path = self._resolve(rel_path)
        entry = self._entries.get(self._rel(path))
        if entry is None:
            return None
        return entry.original

    # -- integrity ---------------------------------------------------------
    @staticmethod
    def sha256(data: bytes | None) -> str:
        if data is None:
            return ""
        return hashlib.sha256(data).hexdigest()

