"""Unit tests for the offline pieces of scripts/bench_agent_latency.py."""
from __future__ import annotations

import importlib.util
import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def _load_module():
    path = Path(__file__).resolve().parents[2] / "scripts" / "bench_agent_latency.py"
    spec = importlib.util.spec_from_file_location("bench_agent_latency", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_extract_timings_from_ollama_json():
    module = _load_module()
    payload = json.dumps(
        {
            "prompt_eval_count": 512,
            "prompt_eval_duration": 2_000_000_000,
            "eval_count": 7,
            "load_duration": 50_000_000,
        }
    ).encode("utf-8")
    timings = module.extract_timings(payload)
    assert timings["prompt_eval_count"] == 512
    assert timings["prompt_eval_duration"] == 2_000_000_000
    assert timings["eval_count"] == 7
    assert timings["load_duration"] == 50_000_000


def test_extract_timings_from_openai_sse_usage():
    module = _load_module()
    payload = (
        b'data: {"choices": [{"delta": {"content": "OK"}}]}\n\n'
        b'data: {"usage": {"prompt_tokens": 4096, "completion_tokens": 2}}\n\n'
        b"data: [DONE]\n\n"
    )
    timings = module.extract_timings(payload)
    assert timings["prompt_tokens"] == 4096
    assert timings["completion_tokens"] == 2


def test_timing_proxy_relays_and_records_usage():
    module = _load_module()

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(length)
            body = b'data: {"usage": {"prompt_tokens": 123, "completion_tokens": 1}}\n\ndata: [DONE]\n\n'
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    upstream_thread.start()
    host, port = upstream.server_address[:2]
    proxy = module.TimingProxy(f"http://{host}:{port}")
    base = proxy.start()
    try:
        request = urllib.request.Request(
            f"{base}/v1/chat/completions",
            data=b'{"model":"x"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read().decode("utf-8")
        assert "prompt_tokens" in body
        assert proxy.records, "proxy recorded no request"
        record = proxy.records[-1]
        assert record["path"] == "/v1/chat/completions"
        assert record["status"] == 200
        assert record["prompt_tokens"] == 123
    finally:
        proxy.stop()
        upstream.shutdown()
        upstream.server_close()


def test_extract_timings_reads_cached_tokens_from_usage():
    module = _load_module()
    payload = (
        b'data: {"usage": {"prompt_tokens": 4096, "completion_tokens": 2, '
        b'"prompt_tokens_details": {"cached_tokens": 3200}}}\n\n'
        b"data: [DONE]\n\n"
    )
    timings = module.extract_timings(payload)
    assert timings["prompt_tokens"] == 4096
    assert timings["cached_tokens"] == 3200


def test_evaluate_acceptance_gates_ttft_and_cached_ratio():
    module = _load_module()
    assert (
        module.evaluate_acceptance(
            [
                {
                    "name": "new_session_after_warm",
                    "status": "ok",
                    "first_text_s": 12.0,
                    "cached_ratio": 0.9,
                }
            ],
            threshold=25.0,
            min_cached_ratio=0.8,
        )
        == []
    )
    slow = module.evaluate_acceptance(
        [{"name": "new_session_after_warm", "status": "ok", "first_text_s": 30.0}],
        threshold=25.0,
        min_cached_ratio=0.8,
    )
    assert slow and "TTFT" in slow[0]
    cold = module.evaluate_acceptance(
        [
            {
                "name": "new_session_after_warm",
                "status": "ok",
                "first_text_s": 12.0,
                "cached_ratio": 0.4,
            }
        ],
        threshold=25.0,
        min_cached_ratio=0.8,
    )
    assert cold and "cached ratio" in cold[0]
    assert (
        module.evaluate_acceptance(
            [{"name": "fresh_session", "status": "ok", "first_text_s": 99.0}],
            threshold=25.0,
        )
        == []
    )


def test_detect_contention_flags_other_resident_models(monkeypatch):
    module = _load_module()
    monkeypatch.setattr(
        module,
        "_resident_models",
        lambda _url: [
            {"name": "qwen2.5:3b", "context_length": 8192},
            {"name": "granite4.1:3b", "context_length": 8192},
        ],
    )
    info = module.detect_contention("http://127.0.0.1:11434/v1", "ollama/granite4.1:3b")
    assert info["other_models"] == ["qwen2.5:3b"]
    assert {entry["name"] for entry in info["resident"]} == {
        "qwen2.5:3b",
        "granite4.1:3b",
    }


def test_detect_contention_clean_when_only_target_loaded(monkeypatch):
    module = _load_module()
    monkeypatch.setattr(
        module,
        "_resident_models",
        lambda _url: [{"name": "granite4.1:3b", "context_length": 8192}],
    )
    info = module.detect_contention("http://127.0.0.1:11434/v1", "ollama/granite4.1:3b")
    assert info["other_models"] == []
