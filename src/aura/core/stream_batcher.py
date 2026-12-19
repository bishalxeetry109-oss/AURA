"""Time/coalescing buffer for streamed token deltas.

Collectors call :meth:`append` per token; the UI timer calls :meth:`take`
at 20-30 FPS (30-50 ms) so the widget repaints at most ~25x/sec instead of
once per token. Pure logic (no Qt) so it is unit-testable headlessly; the
Qt side owns the QTimer.
"""
from __future__ import annotations

FLUSH_INTERVAL_MS = 40
MAX_BUFFER_CHARS = 8192


class StreamBatcher:
    """Accumulates deltas until a flush is due or the buffer fills."""

    def __init__(self, flush_interval_ms: int = FLUSH_INTERVAL_MS, max_chars: int = MAX_BUFFER_CHARS) -> None:
        self.flush_interval_ms = flush_interval_ms
        self.max_chars = max_chars
        self._pending: list[str] = []
        self._chars = 0
        self._last_flush_ms = 0.0

    def append(self, text: str, *, now_ms: float | None = None) -> str:
        """Buffer a delta; returns text to render now ('' if still buffering)."""
        if not text:
            return ""
        self._pending.append(text)
        self._chars += len(text)
        if self._chars >= self.max_chars:
            return self.take(now_ms=now_ms)
        return ""

    def due(self, now_ms: float) -> bool:
        return bool(self._pending) and (now_ms - self._last_flush_ms) >= self.flush_interval_ms

    def take(self, *, now_ms: float | None = None) -> str:
        """Drain the buffer, returning all buffered text ('' when empty)."""
        if not self._pending:
            return ""
        text = "".join(self._pending)
        self._pending.clear()
        self._chars = 0
        if now_ms is not None:
            self._last_flush_ms = now_ms
        return text

    @property
    def pending_chars(self) -> int:
        return self._chars

    def reset(self) -> None:
        self._pending.clear()
        self._chars = 0
