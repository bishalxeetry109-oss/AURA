"""Local file history (VS Code-style Timeline snapshots)."""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path

from aura.core.config import data_dir

MAX_ENTRIES = 40


@dataclass(frozen=True)
class HistoryEntry:
    path: Path
    timestamp: float


class LocalHistory:
    """Timestamped text snapshots stored per absolute file path."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else data_dir() / "local-history"

    def _bucket(self, path: str | Path) -> Path:
        key = hashlib.sha1(str(Path(path).resolve()).encode("utf-8")).hexdigest()[:20]
        return self.root / key

    def record(self, path: str | Path, content: str) -> HistoryEntry | None:
        """Store a snapshot unless it matches the most recent one."""
        existing = self.entries(path)
        if existing and self.read(existing[0]) == content:
            return None
        bucket = self._bucket(path)
        bucket.mkdir(parents=True, exist_ok=True)
        now = time.time()
        stamp = int(now * 1000)
        target = bucket / f"{stamp}.snapshot"
        while target.exists():
            stamp += 1
            target = bucket / f"{stamp}.snapshot"
        target.write_text(content, encoding="utf-8")
        self._prune(bucket)
        return HistoryEntry(path=target, timestamp=stamp / 1000.0)

    def entries(self, path: str | Path) -> list[HistoryEntry]:
        bucket = self._bucket(path)
        if not bucket.is_dir():
            return []
        rows: list[HistoryEntry] = []
        for item in bucket.glob("*.snapshot"):
            try:
                timestamp = int(item.stem) / 1000.0
            except ValueError:
                continue
            rows.append(HistoryEntry(path=item, timestamp=timestamp))
        rows.sort(key=lambda entry: entry.timestamp, reverse=True)
        return rows

    def read(self, entry: HistoryEntry) -> str:
        try:
            return entry.path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def clear(self, path: str | Path) -> None:
        bucket = self._bucket(path)
        if not bucket.is_dir():
            return
        for item in bucket.glob("*.snapshot"):
            try:
                item.unlink()
            except OSError:
                pass

    def _prune(self, bucket: Path) -> None:
        snapshots = sorted(bucket.glob("*.snapshot"))
        for item in snapshots[:-MAX_ENTRIES]:
            try:
                item.unlink()
            except OSError:
                pass
