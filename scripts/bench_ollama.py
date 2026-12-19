"""Benchmark local Ollama models: prompt-eval (prefill) and decode tok/s.

Usage:
    python scripts/bench_ollama.py
    python scripts/bench_ollama.py --model qwen2.5-coder:3b --ctx 16384 32768
    python scripts/bench_ollama.py --tokens 128 --base-url http://127.0.0.1:11434

Runs one warm-up generation per model per num_ctx tier (changing num_ctx
reloads the runner), then one measured generation. Each prompt starts with a
unique nonce so Ollama's prefix cache cannot inflate prefill numbers; agent
loops with a stable prefix will prefill faster than this measures. Stdlib
only; nothing is installed or pulled.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

PROMPT = (
    "You are benchmarking. Write a Python function that parses an INI file "
    "into nested dicts, handling comments, sections and key quoting. "
    "Include type hints and a short docstring. "
)


def _generate(base_url: str, model: str, ctx: int, tokens: int, timeout: float = 300.0) -> dict:
    payload = {
        "model": model,
        "prompt": f"Run {time.time_ns()}:\n" + PROMPT * 4,
        "stream": False,
        "options": {"num_predict": tokens, "temperature": 0.2, "num_ctx": ctx},
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    data["_wall_s"] = time.monotonic() - started
    return data


def _tok_per_s(count: object, duration_ns: object) -> float:
    try:
        n, d = float(count), float(duration_ns) / 1e9  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    return n / d if d > 0 and n > 0 else 0.0


def _list_models(base_url: str, timeout: float = 10.0) -> list[str]:
    req = urllib.request.Request(f"{base_url.rstrip('/')}/api/tags", headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    return [str(m.get("name")) for m in data.get("models", []) if isinstance(m, dict) and m.get("name")]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Ollama prefill/decode speed per num_ctx tier")
    parser.add_argument(
        "--model",
        action="append",
        dest="models",
        help="Model tag (repeatable; default: all installed)",
    )
    parser.add_argument("--ctx", type=int, nargs="+", default=[8192, 16384, 32768], help="num_ctx tiers")
    parser.add_argument("--tokens", type=int, default=128, help="Tokens to generate per measured run")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    args = parser.parse_args(argv)

    try:
        models = args.models or _list_models(args.base_url)
    except (urllib.error.URLError, OSError) as exc:
        print(f"Ollama unreachable at {args.base_url}: {exc}", file=sys.stderr)
        return 1
    chat_models = [m for m in models if "embed" not in m.lower()]
    if not chat_models:
        print("No chat models found (only embedding models installed?).", file=sys.stderr)
        return 1

    print(f"{'model':<28} {'num_ctx':>8} {'prefill tok/s':>14} {'decode tok/s':>13} {'load s':>8} {'wall s':>8}")
    for model in chat_models:
        for ctx in args.ctx:
            try:
                # Warm-up per tier: changing num_ctx reloads the runner/KV
                # cache, and that one-off cost must not pollute the numbers.
                _generate(args.base_url, model, ctx, 8)
                r = _generate(args.base_url, model, ctx, args.tokens)
            except Exception as exc:
                print(f"{model:<28} ctx={ctx} failed: {exc}", file=sys.stderr)
                continue
            prefill = _tok_per_s(r.get("prompt_eval_count"), r.get("prompt_eval_duration"))
            decode = _tok_per_s(r.get("eval_count"), r.get("eval_duration"))
            load_s = float(r.get("load_duration") or 0) / 1e9
            print(
                f"{model:<28} {ctx:>8} {prefill:>14.1f} {decode:>13.1f} {load_s:>8.1f} {r.get('_wall_s', 0.0):>8.1f}",
                flush=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
