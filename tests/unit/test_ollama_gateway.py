"""Loopback Ollama gateway: option pinning, passthrough and telemetry."""
from __future__ import annotations

import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from aura.integrations.ollama_gateway import OllamaInferenceGateway, _extract_usage


class _FakeOllama:
    def __init__(self, *, loaded_context: int | None = 8192, stream: bool = True) -> None:
        self.loaded_context = loaded_context
        self.stream = stream
        self.chat_requests: list[dict] = []
        self.generate_requests: list[dict] = []
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        assert self.server is not None
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> str:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):
                return

            def _read_json(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                return json.loads(raw.decode("utf-8"))

            def _send(self, status: int, body: bytes, content_type: str = "application/json"):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):  # noqa: N802
                if self.path == "/api/ps":
                    models = []
                    if fake.loaded_context is not None:
                        models.append(
                            {
                                "name": "qwen2.5-coder:3b",
                                "context_length": fake.loaded_context,
                            }
                        )
                    self._send(200, json.dumps({"models": models}).encode())
                    return
                if self.path == "/v1/models":
                    self._send(200, json.dumps({"data": [{"id": "qwen2.5-coder:3b"}]}).encode())
                    return
                self._send(404, b"{}")

            def do_POST(self):  # noqa: N802
                payload = self._read_json()
                if self.path == "/api/generate":
                    fake.generate_requests.append(payload)
                    self._send(200, json.dumps({"done": True}).encode())
                    return
                if self.path == "/v1/chat/completions":
                    fake.chat_requests.append(payload)
                    if payload.get("stream"):
                        chunks = [
                            {
                                "choices": [
                                    {"delta": {"content": "Hello"}, "finish_reason": None}
                                ]
                            },
                            {
                                "choices": [{"delta": {"content": "!"}, "finish_reason": None}]
                            },
                            {
                                "choices": [
                                    {"delta": {}, "finish_reason": "stop"}
                                ]
                            },
                            {
                                "choices": [],
                                "usage": {
                                    "prompt_tokens": 100,
                                    "completion_tokens": 2,
                                    "prompt_tokens_details": {"cached_tokens": 80},
                                },
                            },
                        ]
                        body = b"".join(
                            f"data: {json.dumps(chunk)}\n\n".encode() for chunk in chunks
                        ) + b"data: [DONE]\n\n"
                        self._send(200, body, content_type="text/event-stream")
                        return
                    self._send(
                        200,
                        json.dumps(
                            {
                                "choices": [
                                    {"message": {"content": "Hello"}, "finish_reason": "stop"}
                                ],
                                "usage": {"prompt_tokens": 100, "completion_tokens": 2},
                            }
                        ).encode(),
                    )
                    return
                self._send(404, b"{}")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self.url

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


def _post_json(url: str, payload: dict) -> bytes:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.read()


def test_extract_usage_parses_sse_usage_block() -> None:
    usage = {
        "choices": [],
        "usage": {
            "prompt_tokens": 12,
            "completion_tokens": 3,
            "prompt_tokens_details": {"cached_tokens": 8},
        },
    }
    body = (
        b'data: {"choices":[{"delta":{"content":"x"}}]}\n\n'
        + f"data: {json.dumps(usage)}\n\n".encode()
    )
    assert _extract_usage(body) == {
        "prompt_tokens": 12,
        "completion_tokens": 3,
        "cached_tokens": 8,
    }


def test_gateway_streams_and_records_turn_telemetry() -> None:
    upstream = _FakeOllama(loaded_context=8192)
    upstream.start()
    gateway = OllamaInferenceGateway(upstream.url, context=8192)
    gateway.start()
    try:
        body = _post_json(
            gateway.v1_url + "/chat/completions",
            {
                "model": "ollama/qwen2.5-coder:3b",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": True,
            },
        )
        assert b"Hello" in body
        assert upstream.chat_requests[0]["stream_options"]["include_usage"] is True
        record = gateway.last_turn()
        assert record is not None
        assert record["model"] == "qwen2.5-coder:3b"
        assert record["prompt_tokens"] == 100
        assert record["cached_tokens"] == 80
        assert record["completion_tokens"] == 2
        assert record["ttft_s"] >= 0
        assert record["duration_s"] >= record["ttft_s"] >= 0
        # Runner already matched the pinned context: no reload request.
        assert upstream.generate_requests == []
    finally:
        gateway.stop()
        upstream.stop()


def test_gateway_pins_context_when_runner_drifted() -> None:
    upstream = _FakeOllama(loaded_context=16384)
    upstream.start()
    gateway = OllamaInferenceGateway(upstream.url, context=8192, keep_alive="2h")
    gateway.start()
    try:
        _post_json(
            gateway.v1_url + "/chat/completions",
            {
                "model": "qwen2.5-coder:3b",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": False,
            },
        )
        assert len(upstream.generate_requests) == 1
        load = upstream.generate_requests[0]
        assert load["model"] == "qwen2.5-coder:3b"
        assert load["keep_alive"] == "2h"
        assert load["options"]["num_ctx"] == 8192
        record = gateway.last_turn()
        assert record is not None
        assert record["prompt_tokens"] == 100
        assert record["completion_tokens"] == 2
        assert record["context"] == 8192
    finally:
        gateway.stop()
        upstream.stop()


def test_gateway_passes_other_endpoints_through() -> None:
    upstream = _FakeOllama()
    upstream.start()
    gateway = OllamaInferenceGateway(upstream.url, context=8192)
    gateway.start()
    try:
        with urllib.request.urlopen(gateway.v1_url + "/models", timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data == {"data": [{"id": "qwen2.5-coder:3b"}]}
    finally:
        gateway.stop()
        upstream.stop()


def test_gateway_stop_releases_server() -> None:
    upstream = _FakeOllama()
    upstream.start()
    gateway = OllamaInferenceGateway(upstream.url, context=8192)
    try:
        url = gateway.start()
        assert url.endswith("/v1")
        assert gateway.running is True
        gateway.stop()
        assert gateway.running is False
        assert gateway.v1_url == ""
    finally:
        upstream.stop()


def test_gateway_counts_tool_rounds_and_tool_result_tokens() -> None:
    upstream = _FakeOllama()
    upstream.start()
    gateway = OllamaInferenceGateway(upstream.url, context=8192)
    gateway.start()
    try:
        user_turn = {
            "model": "ollama/qwen2.5-coder:3b",
            "messages": [{"role": "user", "content": "fix the bug"}],
            "stream": True,
        }
        _post_json(gateway.v1_url + "/chat/completions", user_turn)
        assert gateway.last_turn()["round"] == 1
        assert gateway.last_turn()["tool_result_tokens_est"] == 0

        tool_round = {
            "model": "ollama/qwen2.5-coder:3b",
            "messages": [
                {"role": "user", "content": "fix the bug"},
                {"role": "assistant", "content": "reading"},
                {"role": "tool", "content": "x" * 400},
            ],
            "stream": True,
        }
        _post_json(gateway.v1_url + "/chat/completions", tool_round)
        record = gateway.last_turn()
        assert record["round"] == 2
        assert record["tool_result_tokens_est"] == 100

        _post_json(gateway.v1_url + "/chat/completions", user_turn)
        assert gateway.last_turn()["round"] == 1
    finally:
        gateway.stop()
        upstream.stop()
