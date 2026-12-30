"""Loopback inference gateway for the local Kilo -> Ollama request path.

Kilo speaks the OpenAI-compatible API, which does not let the caller pin
Ollama's runner context per request. This gateway forwards ``/v1/*`` traffic
to the real Ollama server, pins the model context and keep-alive through the
native ``/api/ps`` + ``/api/generate`` endpoints before a chat request, and
records per-turn timing (TTFT, prompt/completion tokens, cached tokens) from
the streamed usage chunk. It never changes message content.
"""

from __future__ import annotations

import collections
import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

_CONTEXT_CHECK_TTL_SECONDS = 15.0
_DEFAULT_RING_SIZE = 50
_MODEL_PREFIX = "ollama/"


def _normalize_model_name(model: object) -> str:
    name = str(model or "").strip()
    if name.startswith(_MODEL_PREFIX):
        name = name[len(_MODEL_PREFIX):]
    return name


def _summarize_messages(payload: dict[str, Any]) -> tuple[str, int]:
    """Return the last message role and the characters of tool results in context."""
    messages = payload.get("messages")
    if not isinstance(messages, list):
        return "", 0
    last_role = ""
    tool_chars = 0
    for message in messages:
        if not isinstance(message, dict):
            continue
        last_role = str(message.get("role") or "")
        if last_role != "tool":
            continue
        content = message.get("content")
        if isinstance(content, str):
            tool_chars += len(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    tool_chars += len(part["text"])
                elif isinstance(part, str):
                    tool_chars += len(part)
    return last_role, tool_chars


def _extract_usage(payload: bytes) -> dict[str, Any]:
    """Pull OpenAI usage fields from a JSON or SSE response body."""
    usage: dict[str, Any] = {}
    text = payload.decode("utf-8", errors="replace")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        candidate = line
        if line.startswith("data:"):
            candidate = line[5:].strip()
            if candidate in ("", "[DONE]"):
                continue
        try:
            obj = json.loads(candidate)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        block = obj.get("usage")
        if not isinstance(block, dict):
            continue
        if isinstance(block.get("prompt_tokens"), int):
            usage["prompt_tokens"] = block["prompt_tokens"]
        if isinstance(block.get("completion_tokens"), int):
            usage["completion_tokens"] = block["completion_tokens"]
        details = block.get("prompt_tokens_details")
        if isinstance(details, dict) and isinstance(details.get("cached_tokens"), int):
            usage["cached_tokens"] = details["cached_tokens"]
    return usage


class _DeltaWatcher:
    """Feeds streamed SSE bytes and records when the first model delta lands."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self.first_delta_at: float | None = None
        self.tool_call_chunks = 0

    def feed(self, chunk: bytes, now: float) -> None:
        self._buf.extend(chunk)
        while b"\n" in self._buf:
            raw_line, _, rest = self._buf.partition(b"\n")
            self._buf = bytearray(rest)
            line = raw_line.strip()
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if not payload or payload == b"[DONE]":
                continue
            try:
                obj = json.loads(payload)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            choices = obj.get("choices")
            if not isinstance(choices, list) or not choices:
                continue
            first = choices[0]
            delta = first.get("delta") if isinstance(first, dict) else None
            if not isinstance(delta, dict):
                continue
            if delta.get("tool_calls"):
                self.tool_call_chunks += 1
            if (
                self.first_delta_at is None
                and (
                    delta.get("content")
                    or delta.get("tool_calls")
                    or delta.get("reasoning_content")
                    or delta.get("reasoning")
                )
            ):
                self.first_delta_at = now


class OllamaInferenceGateway:
    """Loopback HTTP proxy in front of Ollama's OpenAI-compatible API."""

    def __init__(
        self,
        upstream_url: str,
        *,
        context: int = 0,
        keep_alive: str = "1h",
        timeout: float = 1800.0,
        ring_size: int = _DEFAULT_RING_SIZE,
    ) -> None:
        parsed = urlsplit(
            upstream_url if "://" in upstream_url else f"http://{upstream_url}"
        )
        self.scheme = parsed.scheme or "http"
        self.upstream_host = parsed.hostname or "127.0.0.1"
        self.upstream_port = parsed.port or (443 if self.scheme == "https" else 80)
        self.upstream_root = f"{self.scheme}://{self.upstream_host}:{self.upstream_port}"
        self.context = self._valid_context(context)
        self.keep_alive = str(keep_alive or "1h")
        self.timeout = float(timeout)
        self._records: collections.deque[dict[str, Any]] = collections.deque(
            maxlen=max(1, int(ring_size))
        )
        self._lock = threading.Lock()
        self._context_checked: dict[str, tuple[float, int]] = {}
        self._context_lock = threading.Lock()
        self._turn_round = 0
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @staticmethod
    def _valid_context(context: object) -> int:
        try:
            value = int(context or 0)
        except (TypeError, ValueError):
            return 0
        return value if value > 0 else 0

    @property
    def url(self) -> str:
        if self._server is None:
            return ""
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    @property
    def v1_url(self) -> str:
        url = self.url
        return f"{url}/v1" if url else ""

    @property
    def running(self) -> bool:
        return self._server is not None

    def configure(self, *, context: int | None = None, keep_alive: str | None = None) -> None:
        new_context = self._valid_context(context) if context is not None else self.context
        if new_context != self.context:
            self.context = new_context
            with self._context_lock:
                self._context_checked.clear()
        if keep_alive is not None:
            self.keep_alive = str(keep_alive or "1h")

    def ensure_started(self) -> str:
        if self._server is None:
            return self.start()
        return self.v1_url

    def start(self) -> str:
        if self._server is not None:
            return self.v1_url
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:  # noqa: N802
                self._forward("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._forward("POST")

            def _forward(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw_body = self.rfile.read(length) if length else b""
                path = self.path.split("?", 1)[0]
                payload: dict[str, Any] | None = None
                body = raw_body
                if method == "POST" and path.rstrip("/").endswith("/chat/completions"):
                    try:
                        parsed = json.loads(raw_body.decode("utf-8"))
                    except Exception:
                        parsed = None
                    if isinstance(parsed, dict):
                        payload = parsed
                        gateway._prepare_chat_payload(payload)
                        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                started_at = time.monotonic()
                started_wall = time.time()
                conn = gateway._upstream_connection()
                headers = {
                    key: value
                    for key, value in self.headers.items()
                    if key.lower()
                    not in {"host", "content-length", "connection", "accept-encoding"}
                }
                if body:
                    headers["Content-Length"] = str(len(body))
                try:
                    conn.request(method, self.path, body=body or None, headers=headers)
                    resp = conn.getresponse()
                    self.send_response(resp.status)
                    for name, value in resp.getheaders():
                        if name.lower() in {
                            "transfer-encoding",
                            "content-length",
                            "connection",
                        }:
                            continue
                        self.send_header(name, value)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    watcher = _DeltaWatcher()
                    captured = bytearray()
                    while True:
                        chunk = resp.read1(4096)
                        if not chunk:
                            break
                        now = time.monotonic()
                        watcher.feed(chunk, now)
                        if len(captured) < 4_000_000:
                            captured.extend(chunk)
                        try:
                            self.wfile.write(chunk)
                            self.wfile.flush()
                        except Exception:
                            break
                    ended_at = time.monotonic()
                    if payload is not None:
                        gateway._record_chat(
                            payload,
                            resp.status,
                            started_at,
                            started_wall,
                            ended_at,
                            watcher,
                            bytes(captured),
                        )
                except Exception as exc:  # noqa: BLE001
                    try:
                        self.send_response(502)
                        self.send_header("Connection", "close")
                        self.send_header("Content-Type", "text/plain; charset=utf-8")
                        self.end_headers()
                        self.wfile.write(str(exc).encode("utf-8", errors="replace"))
                    except Exception:
                        pass
                finally:
                    conn.close()
                    self.close_connection = True

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            daemon=True,
            name="ollama-inference-gateway",
        )
        self._thread.start()
        return self.v1_url

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        if thread is not None:
            try:
                thread.join(timeout=2.0)
            except Exception:
                pass

    def _upstream_connection(self) -> http.client.HTTPConnection:
        if self.scheme == "https":
            return http.client.HTTPSConnection(
                self.upstream_host, self.upstream_port, timeout=self.timeout
            )
        return http.client.HTTPConnection(
            self.upstream_host, self.upstream_port, timeout=self.timeout
        )

    def _prepare_chat_payload(self, payload: dict[str, Any]) -> None:
        if payload.get("stream"):
            stream_options = payload.get("stream_options")
            if not isinstance(stream_options, dict):
                stream_options = {}
            stream_options["include_usage"] = True
            payload["stream_options"] = stream_options
        self._ensure_context(_normalize_model_name(payload.get("model")))

    def _ensure_context(self, model: str) -> None:
        if not model or not self.context:
            return
        now = time.monotonic()
        with self._context_lock:
            cached = self._context_checked.get(model)
            if cached is not None and now - cached[0] < _CONTEXT_CHECK_TTL_SECONDS:
                return
        with self._context_lock:
            cached = self._context_checked.get(model)
            if cached is not None and time.monotonic() - cached[0] < _CONTEXT_CHECK_TTL_SECONDS:
                return
            try:
                loaded_context = self._observed_context(model)
                if loaded_context == self.context:
                    self._context_checked[model] = (time.monotonic(), self.context)
                    return
            except Exception:
                pass
            try:
                self._api_post(
                    "/api/generate",
                    {
                        "model": model,
                        "prompt": "",
                        "keep_alive": self.keep_alive,
                        "options": {"num_ctx": self.context},
                    },
                    timeout=min(self.timeout, 300.0),
                )
            except Exception:
                pass
            self._context_checked[model] = (time.monotonic(), self.context)

    def _observed_context(self, model: str) -> int | None:
        data = self._api_get("/api/ps", timeout=5.0)
        for entry in data.get("models", []) if isinstance(data, dict) else []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or entry.get("model") or "")
            if name == model or _normalize_model_name(name) == model:
                value = entry.get("context_length")
                return int(value) if isinstance(value, int) and value > 0 else None
        return None

    def _api_request(
        self, method: str, path: str, body: dict[str, Any] | None, timeout: float
    ) -> dict[str, Any]:
        conn = (
            http.client.HTTPSConnection(
                self.upstream_host, self.upstream_port, timeout=timeout
            )
            if self.scheme == "https"
            else http.client.HTTPConnection(
                self.upstream_host, self.upstream_port, timeout=timeout
            )
        )
        try:
            raw = json.dumps(body).encode("utf-8") if body is not None else None
            headers = {"Content-Type": "application/json"} if raw is not None else {}
            conn.request(method, path, body=raw, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            if resp.status >= 400:
                raise RuntimeError(f"Ollama {path} -> HTTP {resp.status}")
            parsed = json.loads(data.decode("utf-8", errors="replace") or "{}")
            return parsed if isinstance(parsed, dict) else {}
        finally:
            conn.close()

    def _api_get(self, path: str, *, timeout: float = 5.0) -> dict[str, Any]:
        return self._api_request("GET", path, None, timeout)

    def _api_post(
        self, path: str, body: dict[str, Any], *, timeout: float = 60.0
    ) -> dict[str, Any]:
        return self._api_request("POST", path, body, timeout)

    def _record_chat(
        self,
        payload: dict[str, Any],
        status: int,
        started_at: float,
        started_wall: float,
        ended_at: float,
        watcher: _DeltaWatcher,
        response_body: bytes,
    ) -> None:
        duration = max(0.0, ended_at - started_at)
        ttft = (
            max(0.0, watcher.first_delta_at - started_at)
            if watcher.first_delta_at is not None
            else duration
        )
        usage = _extract_usage(response_body)
        completion = int(usage.get("completion_tokens") or 0)
        decode_window = max(0.0, duration - ttft)
        last_role, tool_chars = _summarize_messages(payload)
        with self._lock:
            if last_role == "user" or self._turn_round <= 0:
                self._turn_round = 1
            else:
                self._turn_round += 1
            round_index = self._turn_round
            record: dict[str, Any] = {
                "started_at": round(started_wall, 3),
                "model": _normalize_model_name(payload.get("model")),
                "stream": bool(payload.get("stream")),
                "status": int(status),
                "duration_s": round(duration, 3),
                "ttft_s": round(ttft, 3),
                "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                "cached_tokens": int(usage.get("cached_tokens") or 0),
                "completion_tokens": completion,
                "decode_tokens_per_s": (
                    round(completion / decode_window, 1)
                    if completion > 0 and decode_window > 0.05
                    else 0.0
                ),
                "tool_call_chunks": int(watcher.tool_call_chunks),
                "tool_result_tokens_est": tool_chars // 4,
                "round": round_index,
                "context": self.context,
            }
            self._records.append(record)

    def last_turn(self) -> dict[str, Any] | None:
        with self._lock:
            return dict(self._records[-1]) if self._records else None

    def history(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(record) for record in self._records]

    def clear_history(self) -> None:
        with self._lock:
            self._records.clear()
