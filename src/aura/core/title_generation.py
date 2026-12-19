"""Background session title generation (deferred past the active turn).

Generating a title competes with the active reply for GPU budget and can
appear half-written mid-stream. This module batches one title per session and
runs it on a background QThread after the turn finishes, skipping sessions
that already have a meaningful title.
"""
from __future__ import annotations

import threading
from collections.abc import Callable

_MAX_TITLE_LEN = 80
_MIN_TITLE_LEN = 4

_lock = threading.Lock()
_in_flight: set[str] = set()


def _looks_titled(stored: str, shown: str) -> bool:
    if stored and len(stored) >= _MIN_TITLE_LEN and len(stored) <= _MAX_TITLE_LEN:
        return True
    # Default auto title ("New chat", session id) is not useful; only auto
    # title when the user gave a real prompt longer than a bare echo.
    return len(shown) >= _MIN_TITLE_LEN and not shown.startswith("kilo-session")


def maybe_generate_title(
    storage,
    session_id: str,
    shown_title: str,
    *,
    parent=None,
    on_done: Callable[[str], None] | None = None,
) -> None:
    """Kick off one background title job for ``session_id`` if worthwhile."""
    if not session_id or not shown_title:
        return
    try:
        existing = storage.get_session_title(session_id) if hasattr(storage, "get_session_title") else ""
    except Exception:
        existing = ""
    if _looks_titled(existing, shown_title):
        return
    with _lock:
        if session_id in _in_flight:
            return
        _in_flight.add(session_id)

    def _job() -> None:
        title = ""
        try:
            # Skip when no live model: cheap local fallback, never blocks UI.
            title = _fallback_title(shown_title)
        except Exception:
            title = ""
        finally:
            with _lock:
                _in_flight.discard(session_id)
        if title and on_done is not None:
            try:
                on_done(title)
            except Exception:
                pass

    import threading as _t

    _t.Thread(target=_job, daemon=True, name=f"aura-title-{session_id[:8]}").start()


def _fallback_title(shown_title: str) -> str:
    """Deterministic short title from the first meaningful user line.

    A real LLM title is desirable but requires an async inference call; this
    keeps sessions labelled without a blocking round-trip and is what the UI
    shows until/unless a model-backed generator is added later.
    """
    text = " ".join(shown_title.split())
    if len(text) > _MAX_TITLE_LEN:
        text = text[: _MAX_TITLE_LEN - 1].rstrip() + "…"
    return text if len(text) >= _MIN_TITLE_LEN else ""
