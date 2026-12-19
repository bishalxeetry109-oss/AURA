"""Inline (ghost-text) completion logic: FIM prompting, cleanup, debounce.

Qt-free so it is unit-testable. The editor widget owns timers/threads and
painting; this module owns prompt shaping and request lifecycle:

- ``schedule`` replaces any pending request and bumps the generation;
- ``poll`` hands out the pending request once the debounce elapsed;
- ``invalidate`` (cursor move / typing / accept / dismiss) makes every
  in-flight result stale;
- ``accept_result`` only returns cleaned text for the current generation.
"""
from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_COMPLETION_MODEL = "qwen2.5-coder:1.5b"
DEFAULT_COMPLETION_BASE_URL = "http://127.0.0.1:11434"

_MAX_PREFIX_CHARS = 4000
_MAX_SUFFIX_CHARS = 1500
_MAX_COMPLETION_LINES = 3
_FIM_MARKERS = ("<|fim_prefix|>", "<|fim_suffix|>", "<|fim_middle|>", "<|endoftext|>")


@dataclass(frozen=True)
class CompletionRequest:
    request_id: int
    prompt: str
    model: str


Poster = Callable[[str, str], str]


def build_fim_prompt(prefix: str, suffix: str) -> str:
    """Ollama/qwen-coder fill-in-the-middle prompt (sent with ``raw=true``)."""
    head = prefix[-_MAX_PREFIX_CHARS:]
    tail = suffix[:_MAX_SUFFIX_CHARS]
    return f"<|fim_prefix|>{head}<|fim_suffix|>{tail}<|fim_middle|>"


def clean_completion(raw: str, *, max_lines: int = _MAX_COMPLETION_LINES) -> str:
    """Trim a raw FIM continuation to a ghost-text suggestion ('' if unusable)."""
    if not raw:
        return ""
    for marker in _FIM_MARKERS:
        idx = raw.find(marker)
        if idx >= 0:
            raw = raw[:idx]
    lines = raw.split("\n")
    # Drop a wrapping code fence when the model answers with one.
    non_empty = [i for i, ln in enumerate(lines) if ln.strip()]
    if non_empty and lines[non_empty[0]].strip().startswith("```"):
        last = non_empty[-1]
        end = last if lines[last].strip().startswith("```") else len(lines)
        lines = lines[non_empty[0] + 1 : end]
    out: list[str] = []
    for line in lines:
        if not line.strip():
            if out:
                break  # blank line ends the suggestion
            continue  # leading blank lines carry no indentation intent
        out.append(line.rstrip())
        if len(out) >= max_lines:
            break
    return "\n".join(out).rstrip()


class InlineCompletionController:
    """Debounce + generation guard for ghost-text requests."""

    def __init__(self, poster: Poster, model: str = DEFAULT_COMPLETION_MODEL, debounce_s: float = 0.4) -> None:
        self._poster = poster
        self.model = model
        self._debounce_s = debounce_s
        self._generation = 0
        self._pending: CompletionRequest | None = None
        self._due_at: float | None = None

    @property
    def generation(self) -> int:
        return self._generation

    @property
    def poster(self) -> Poster:
        return self._poster

    def schedule(self, prefix: str, suffix: str, now: float) -> int | None:
        """Queue a completion for ``now + debounce``; returns the request id."""
        if not prefix.strip():
            self.invalidate()
            return None
        self._generation += 1
        request = CompletionRequest(
            request_id=self._generation,
            prompt=build_fim_prompt(prefix, suffix),
            model=self.model,
        )
        self._pending = request
        self._due_at = now + self._debounce_s
        return request.request_id

    def poll(self, now: float) -> CompletionRequest | None:
        """Take the pending request once its debounce window has elapsed."""
        if self._pending is None or self._due_at is None or now < self._due_at:
            return None
        request, self._pending, self._due_at = self._pending, None, None
        return request

    def invalidate(self) -> None:
        self._generation += 1
        self._pending = None
        self._due_at = None

    def accept_result(self, request_id: int, raw: str) -> str | None:
        """Cleaned ghost text for ``request_id``; None when stale/empty."""
        if request_id != self._generation:
            return None
        cleaned = clean_completion(raw)
        return cleaned or None

    def fetch(self, request: CompletionRequest) -> str:
        """Run the poster for a polled request (call off the GUI thread)."""
        try:
            return self._poster(request.prompt, request.model)
        except Exception:
            return ""


def make_ollama_fim_poster(
    base_url: str = DEFAULT_COMPLETION_BASE_URL,
    *,
    timeout: float = 8.0,
    opener: Callable | None = None,
) -> Poster:
    """Poster hitting Ollama ``/api/generate`` with ``raw=true`` FIM prompting."""
    open_fn = opener or urllib.request.urlopen

    def _poster(prompt: str, model: str) -> str:
        payload = {
            "model": model,
            "prompt": prompt,
            "raw": True,
            "stream": False,
            "options": {
                "temperature": 0.2,
                "num_ctx": 4096,
                "num_predict": 64,
                "stop": [*_FIM_MARKERS],
            },
        }
        req = urllib.request.Request(
            f"{base_url.rstrip('/')}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with open_fn(req, timeout=timeout) as resp:  # noqa: S310 - fixed loopback/API URL from settings
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return str(data.get("response", ""))

    return _poster
