"""Measure local coding-agent latency through the real Kilo ACP -> Ollama path.

Usage:
    python scripts/bench_agent_latency.py
    python scripts/bench_agent_latency.py --scenarios new_session_after_warm --threshold 25
    python scripts/bench_agent_latency.py --model ollama/qwen2.5-coder:1.5b --no-proxy
    python scripts/bench_agent_latency.py --json-out ~/.capy/work/latency.json

Opt-in (never part of the unit suite). Creates a throwaway workspace with a
`.kilocode/kilo.json` matching the active project config, connects a real
`KiloACPClient`, and reports per-scenario connect/initialize/session/prompt
timings. An optional loopback proxy in front of Ollama captures the
`prompt_eval_count` / `prompt_eval_duration` / `eval_count` fields so cached
vs newly evaluated tokens can be confirmed instead of inferred.

`fresh_session` is only a genuinely cold prefill when Ollama's KV cache has
not already seen Kilo's prefix (restart Ollama, or load a model not used yet).
"""
from __future__ import annotations

import argparse
import http.client
import json
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from aura.integrations.kilo_acp import (  # noqa: E402
    AgentMessageDelta,
    KiloACPClient,
    PermissionRequest,
    PromptTimeoutPolicy,
    ToolCallStart,
    UsageUpdate,
)

DEFAULT_MODEL = "ollama/granite4.1:3b"
DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_THRESHOLD = 25.0
DEFAULT_MIN_CACHED_RATIO = 0.8
ALL_SCENARIOS = (
    "fresh_session",
    "same_session_repeat",
    "new_session_after_warm",
    "new_session_after_config_reformat",
    "after_model_switch",
)
ACCEPTANCE_SCENARIOS = ("new_session_after_warm", "new_session_after_config_reformat")
TIMING_FIELDS = (
    "prompt_eval_count",
    "prompt_eval_duration",
    "eval_count",
    "eval_duration",
    "load_duration",
)


def _ollama_api_root(base_url: str) -> str:
    base = str(base_url or "").rstrip("/")
    return base[:-3] if base.endswith("/v1") else base


def _resident_models(base_url: str) -> list[dict[str, Any]]:
    """Read Ollama's currently loaded models (empty list when unreachable)."""
    try:
        import urllib.request

        with urllib.request.urlopen(
            _ollama_api_root(base_url) + "/api/ps", timeout=3.0
        ) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
    except Exception:
        return []
    models = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models, list):
        return []
    return [entry for entry in models if isinstance(entry, dict)]


def detect_contention(base_url: str, model: str) -> dict[str, Any]:
    """Report other models resident while a single-model benchmark runs."""
    wanted = str(model or "").removeprefix("ollama/").strip()
    resident: list[dict[str, Any]] = []
    others: list[str] = []
    for entry in _resident_models(base_url):
        name = str(entry.get("name") or entry.get("model") or "").removeprefix("ollama/")
        if not name:
            continue
        resident.append({"name": name, "context_length": entry.get("context_length")})
        if name != wanted and name not in others:
            others.append(name)
    return {"resident": resident, "other_models": others}


def evaluate_acceptance(
    scenarios: list[dict[str, Any]],
    *,
    threshold: float = DEFAULT_THRESHOLD,
    min_cached_ratio: float = DEFAULT_MIN_CACHED_RATIO,
) -> list[str]:
    """Return failure reasons for the warm-cache acceptance scenarios."""
    failures: list[str] = []
    for entry in scenarios:
        name = str(entry.get("name") or "")
        if name not in ACCEPTANCE_SCENARIOS or entry.get("status") != "ok":
            continue
        ttft = entry.get("first_text_s")
        if ttft is None or float(ttft) > threshold:
            failures.append(f"{name}: TTFT {ttft}s > {threshold}s")
            continue
        ratio = entry.get("cached_ratio")
        if (
            name == "new_session_after_warm"
            and isinstance(ratio, float)
            and ratio < min_cached_ratio
        ):
            failures.append(
                f"{name}: cached ratio {ratio} < {min_cached_ratio} (TTFT {ttft}s <= {threshold}s)"
            )
    return failures


def extract_timings(payload: bytes) -> dict[str, Any]:
    """Pull Ollama timing/usage fields from a JSON or SSE response body."""
    timings: dict[str, Any] = {}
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
        for key in TIMING_FIELDS:
            value = obj.get(key)
            if isinstance(value, (int, float)):
                timings[key] = value
        usage = obj.get("usage")
        if isinstance(usage, dict):
            if isinstance(usage.get("prompt_tokens"), int):
                timings["prompt_tokens"] = usage["prompt_tokens"]
            if isinstance(usage.get("completion_tokens"), int):
                timings["completion_tokens"] = usage["completion_tokens"]
            details = usage.get("prompt_tokens_details")
            if isinstance(details, dict) and isinstance(details.get("cached_tokens"), int):
                timings["cached_tokens"] = details["cached_tokens"]
    return timings


class TimingProxy:
    """Loopback HTTP proxy that records Ollama timing fields per request."""

    def __init__(self, upstream_url: str, *, timeout: float = 900.0) -> None:
        parsed = urlsplit(upstream_url if "://" in upstream_url else f"http://{upstream_url}")
        self.upstream_host = parsed.hostname or "127.0.0.1"
        self.upstream_port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self.timeout = timeout
        self.records: list[dict[str, Any]] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        if self._server is None:
            return ""
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> str:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                self._forward("GET")

            def do_POST(self) -> None:
                self._forward("POST")

            def _forward(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                started = time.monotonic()
                conn = http.client.HTTPConnection(
                    proxy.upstream_host, proxy.upstream_port, timeout=proxy.timeout
                )
                headers = {
                    key: value
                    for key, value in self.headers.items()
                    if key.lower()
                    not in {"host", "content-length", "connection", "accept-encoding"}
                }
                try:
                    conn.request(method, self.path, body=body or None, headers=headers)
                    resp = conn.getresponse()
                    self.send_response(resp.status)
                    for name, value in resp.getheaders():
                        if name.lower() in {"transfer-encoding", "content-length", "connection"}:
                            continue
                        self.send_header(name, value)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    buf = bytearray()
                    while True:
                        chunk = resp.read1(1024)
                        if not chunk:
                            break
                        buf.extend(chunk)
                        try:
                            self.wfile.write(chunk)
                            self.wfile.flush()
                        except Exception:
                            break
                    proxy._record(method, self.path, resp.status, started, bytes(buf))
                except Exception as exc:  # noqa: BLE001
                    try:
                        self.send_response(502)
                        self.send_header("Connection", "close")
                        self.end_headers()
                        self.wfile.write(str(exc).encode("utf-8", errors="replace"))
                    except Exception:
                        pass
                finally:
                    conn.close()
                    self.close_connection = True

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.url

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _record(
        self, method: str, path: str, status: int, started: float, payload: bytes
    ) -> None:
        record: dict[str, Any] = {
            "method": method,
            "path": path.split("?", 1)[0],
            "status": status,
            "duration_s": round(time.monotonic() - started, 3),
            "response_bytes": len(payload),
        }
        record.update(extract_timings(payload))
        self.records.append(record)


def _model_config(model: str, base_url: str) -> dict[str, Any]:
    model_id = model.removeprefix("ollama/")
    return {
        "model": f"ollama/{model_id}",
        "small_model": f"ollama/{model_id}",
        "provider": {
            "ollama": {
                "options": {"baseURL": base_url},
                "models": {
                    model_id: {
                        "name": model_id,
                        "tool_call": True,
                        "limit": {"context": 8192, "output": 1024, "keep_alive": "1h"},
                        "options": {"temperature": 0.2, "top_p": 1.0},
                    }
                },
            }
        },
        "permission": {"edit": "ask", "write": "ask", "bash": "ask"},
        "tool_output": {"max_lines": 120, "max_bytes": 8000},
    }


def _make_workspace(model: str, base_url: str) -> Path:
    ws = Path(tempfile.mkdtemp(prefix="kali-bench-"))
    (ws / "README.md").write_text("# Demo\n\nLatency bench workspace.\n", encoding="utf-8")
    config_dir = ws / ".kilocode"
    config_dir.mkdir(parents=True, exist_ok=True)
    config = _model_config(model, base_url)
    (config_dir / "kilo.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    return ws


def _reformat_config(ws: Path) -> None:
    path = ws / ".kilocode" / "kilo.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(data, sort_keys=True, separators=(",", ": ")) + "\n\n", encoding="utf-8")


def _active_defaults() -> tuple[str, str]:
    model, base_url = DEFAULT_MODEL, DEFAULT_BASE_URL
    candidates = [Path.cwd() / ".kilocode" / "kilo.json"]
    for candidate in candidates:
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data.get("model"), str):
            model = data["model"]
        try:
            url = data["provider"]["ollama"]["options"]["baseURL"]
            if isinstance(url, str) and url.strip():
                base_url = url.strip()
        except Exception:
            pass
        break
    return model, base_url


def _run_prompt(client: KiloACPClient, session_id: str, label: str, prompt: str) -> dict[str, Any]:
    started = time.perf_counter()
    first_text: float | None = None
    used_tokens: int | None = None
    tool_events = 0
    output_chars = 0

    def on_event(event: Any) -> None:
        nonlocal first_text, used_tokens, tool_events, output_chars
        if isinstance(event, AgentMessageDelta):
            if not getattr(event, "replayed", False) and first_text is None:
                first_text = time.perf_counter() - started
            output_chars += len(event.text)
        elif isinstance(event, UsageUpdate):
            used_tokens = int(event.used)
        elif isinstance(event, ToolCallStart):
            tool_events += 1

    def on_permission(request: PermissionRequest) -> None:
        options = list(getattr(request, "options", ()) or ())
        opt = next(
            (o for o in options if getattr(o, "kind", "") in {"reject_once", "reject_always"}),
            None,
        )
        client.resolve_permission(request.request_id, opt.option_id if opt else None)

    client.on_event = on_event
    client.on_permission = on_permission
    status = "ok"
    error = ""
    try:
        client.send_prompt(
            session_id,
            prompt,
            policy=PromptTimeoutPolicy(
                name="bench",
                first_event_timeout=900.0,
                stall_timeout=900.0,
                prompt_timeout=1800.0,
            ),
        )
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        error = f"{type(exc).__name__}: {exc}"
    total = time.perf_counter() - started
    client.on_event = None
    client.on_permission = None
    return {
        "label": label,
        "status": status,
        "error": error,
        "first_text_s": round(first_text, 3) if first_text is not None else None,
        "total_s": round(total, 3),
        "context_tokens": used_tokens,
        "tool_events": tool_events,
        "output_chars": output_chars,
    }


def main(argv: list[str] | None = None) -> int:
    default_model, default_base_url = _active_defaults()
    parser = argparse.ArgumentParser(description="Benchmark Kilo ACP -> Ollama turn latency")
    parser.add_argument("--model", default=default_model, help="Model id, e.g. ollama/granite4.1:3b")
    parser.add_argument("--alt-model", default="", help="Second model for after_model_switch")
    parser.add_argument("--base-url", default=default_base_url, help="Ollama OpenAI-compatible base URL")
    parser.add_argument(
        "--scenarios",
        default="all",
        help="Comma-separated scenario names, or 'all'",
    )
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="Acceptance TTFT in seconds")
    parser.add_argument(
        "--min-cached-ratio",
        type=float,
        default=DEFAULT_MIN_CACHED_RATIO,
        help="Minimum cached-token ratio for new_session_after_warm",
    )
    parser.add_argument("--no-proxy", action="store_true", help="Talk to Ollama directly (no timing proxy)")
    parser.add_argument("--json-out", default="", help="Write the full JSON report to this file")
    args = parser.parse_args(argv)

    scenarios = list(ALL_SCENARIOS) if args.scenarios == "all" else [
        part.strip() for part in args.scenarios.split(",") if part.strip()
    ]
    unknown = [s for s in scenarios if s not in ALL_SCENARIOS]
    if unknown:
        parser.error(f"unknown scenario(s): {', '.join(unknown)}")

    proxy: TimingProxy | None = None
    upstream_base = args.base_url.rstrip("/")
    contention_before = detect_contention(upstream_base, args.model)
    if contention_before["other_models"]:
        print(
            "WARNING host contention: other Ollama models already resident: "
            + ", ".join(contention_before["other_models"]),
            flush=True,
        )
    base_url = upstream_base
    if not args.no_proxy:
        upstream = base_url[:-3] if base_url.endswith("/v1") else base_url
        proxy = TimingProxy(upstream)
        base_url = proxy.start() + "/v1"

    ws = _make_workspace(args.model, base_url)
    report: dict[str, Any] = {
        "model": args.model,
        "alt_model": args.alt_model or None,
        "workspace": str(ws),
        "prompt": "Reply with exactly: OK",
        "timing_proxy": bool(proxy),
        "threshold_s": args.threshold,
        "min_cached_ratio": args.min_cached_ratio,
        "scenarios": [],
        "contention_before": contention_before,
    }
    failures: list[str] = []
    client = KiloACPClient(binary="kilo", startup_timeout=60.0, request_timeout=180.0, prompt_timeout=1800.0)

    def scenario_usage(start_index: int) -> dict[str, Any]:
        if proxy is None:
            return {}
        entries = proxy.records[start_index:]
        prompt_tokens = sum(int(r.get("prompt_tokens") or 0) for r in entries)
        cached_tokens = sum(int(r.get("cached_tokens") or 0) for r in entries)
        if prompt_tokens <= 0:
            return {}
        return {
            "prompt_tokens": prompt_tokens,
            "cached_tokens": cached_tokens,
            "cached_ratio": round(cached_tokens / prompt_tokens, 3),
        }

    def record(name: str, result: dict[str, Any], usage: dict[str, Any] | None = None) -> None:
        entry = {"name": name, **result, **(usage or {})}
        report["scenarios"].append(entry)
        print(
            f"{name:<34} {entry['status']:<7} "
            f"first_text={entry['first_text_s']}s total={entry['total_s']}s "
            f"tokens={entry['context_tokens']} tools={entry['tool_events']}",
            flush=True,
        )
        if entry["first_text_s"] is None:
            failures.append(f"{name}: no first text delta ({entry['error'] or entry['status']})")

    try:
        t0 = time.perf_counter()
        client.connect(str(ws))
        report["connect_s"] = round(time.perf_counter() - t0, 3)
        t0 = time.perf_counter()
        client.initialize()
        report["initialize_s"] = round(time.perf_counter() - t0, 3)

        def new_session(model: str) -> str:
            session = client.create_session(str(ws))
            sid = str(session.get("sessionId") or session.get("id") or "")
            if not sid:
                raise RuntimeError("create_session returned no session id")
            client.set_model(sid, model)
            return sid

        prompt = "Reply with exactly: OK"

        if "fresh_session" in scenarios:
            sid = new_session(args.model)
            start = len(proxy.records) if proxy is not None else 0
            record(
                "fresh_session",
                _run_prompt(client, sid, "fresh_session", prompt),
                scenario_usage(start),
            )

        if "same_session_repeat" in scenarios:
            if "fresh_session" not in scenarios:
                sid = new_session(args.model)
                _run_prompt(client, sid, "warmup", prompt)
            start = len(proxy.records) if proxy is not None else 0
            record(
                "same_session_repeat",
                _run_prompt(client, sid, "same_session_repeat", prompt),
                scenario_usage(start),
            )

        if "new_session_after_warm" in scenarios:
            warm_sid = new_session(args.model)
            warm_result = _run_prompt(client, warm_sid, "warm_session", prompt)
            report["warm_session"] = warm_result
            try:
                client.close_session(warm_sid)
            except Exception:
                pass
            sid_after = new_session(args.model)
            start = len(proxy.records) if proxy is not None else 0
            record(
                "new_session_after_warm",
                _run_prompt(client, sid_after, "new_session_after_warm", prompt),
                scenario_usage(start),
            )

        if "new_session_after_config_reformat" in scenarios:
            _reformat_config(ws)
            sid_reformat = new_session(args.model)
            start = len(proxy.records) if proxy is not None else 0
            record(
                "new_session_after_config_reformat",
                _run_prompt(client, sid_reformat, "new_session_after_config_reformat", prompt),
                scenario_usage(start),
            )

        if "after_model_switch" in scenarios:
            if not args.alt_model:
                record(
                    "after_model_switch",
                    {
                        "label": "after_model_switch",
                        "status": "skipped",
                        "error": "no --alt-model given",
                        "first_text_s": None,
                        "total_s": 0.0,
                        "context_tokens": None,
                        "tool_events": 0,
                        "output_chars": 0,
                    },
                )
            else:
                sid_alt = new_session(args.alt_model)
                record("after_model_switch", _run_prompt(client, sid_alt, "after_model_switch", prompt))
    except Exception as exc:  # noqa: BLE001
        failures.append(f"runner error: {type(exc).__name__}: {exc}")
        print(f"runner error: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
    finally:
        try:
            client.shutdown()
        except Exception:
            pass
        if proxy is not None:
            report["proxy_requests"] = list(proxy.records)
            proxy.stop()

    contention_after = detect_contention(upstream_base, args.model)
    report["contention_after"] = contention_after
    report["contended"] = bool(
        contention_before["other_models"] or contention_after["other_models"]
    )
    if contention_after["other_models"]:
        print(
            "WARNING host contention after run: other Ollama models resident: "
            + ", ".join(contention_after["other_models"]),
            flush=True,
        )
    if report["contended"]:
        print(
            "NOTE: another client replaced the benchmark model during this run; "
            "re-run on an idle host before treating a failure as a regression.",
            flush=True,
        )

    acceptance_failures = evaluate_acceptance(
        report["scenarios"],
        threshold=args.threshold,
        min_cached_ratio=args.min_cached_ratio,
    )
    acceptance_passed = not acceptance_failures
    for entry in report["scenarios"]:
        if entry["name"] not in ACCEPTANCE_SCENARIOS or entry["status"] != "ok":
            continue
        ttft = entry["first_text_s"]
        ratio = entry.get("cached_ratio")
        ratio_note = f" cached={ratio}" if isinstance(ratio, float) else ""
        verdict = (
            "FAIL"
            if any(str(entry["name"]) in failure for failure in acceptance_failures)
            else "PASS"
        )
        print(
            f"ACCEPTANCE {entry['name']}: TTFT {ttft}s <= {args.threshold}s{ratio_note} -> {verdict}",
            flush=True,
        )
    for failure in acceptance_failures:
        print(f"ACCEPTANCE FAIL: {failure}", flush=True)

    print(f"workspace: {ws}")
    if args.json_out:
        out = Path(args.json_out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"report: {out}")

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}", file=sys.stderr)
        return 1
    if not acceptance_passed:
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
