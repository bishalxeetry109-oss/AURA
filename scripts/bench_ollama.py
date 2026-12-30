"""Benchmark local Ollama models: prompt-eval (prefill) and decode tok/s.

Usage:
    python scripts/bench_ollama.py
    python scripts/bench_ollama.py --model qwen2.5-coder:3b --ctx 16384 32768
    python scripts/bench_ollama.py --tokens 128 --base-url http://127.0.0.1:11434
    python scripts/bench_ollama.py --threads 4 8 --batch 64 256 --ctx 8192

Runs one warm-up generation per model per option combination (changing
num_ctx/thread/batch reloads the runner), then measured generations. Each
prompt starts with a unique nonce so Ollama's prefix cache cannot inflate
prefill numbers; agent loops with a stable prefix will prefill faster than
this measures. Stdlib only; nothing is installed or pulled.
"""
from __future__ import annotations

import argparse
import itertools
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PROMPT = (
    "You are benchmarking. Write a Python function that parses an INI file "
    "into nested dicts, handling comments, sections and key quoting. "
    "Include type hints and a short docstring. "
)


def _generate(
    base_url: str,
    model: str,
    ctx: int,
    tokens: int,
    timeout: float = 900.0,
    *,
    prompt_text: str | None = None,
    threads: int | None = None,
    batch: int | None = None,
) -> dict:
    options: dict = {"num_predict": tokens, "temperature": 0.2, "num_ctx": ctx}
    if threads:
        options["num_thread"] = int(threads)
    if batch:
        options["num_batch"] = int(batch)
    base_prompt = prompt_text or PROMPT * 4
    payload = {
        "model": model,
        "prompt": f"Run {time.time_ns()}:\n" + base_prompt,
        "stream": False,
        "options": options,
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
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/tags", headers={"Accept": "application/json"}
    )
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
    parser.add_argument("--threads", type=int, nargs="+", default=None, help="num_thread values to test")
    parser.add_argument("--batch", type=int, nargs="+", default=None, help="num_batch values to test")
    parser.add_argument("--prompt-file", default="", help="Read the benchmark prompt from this file")
    parser.add_argument("--repeat", type=int, default=1, help="Measured runs per combination (median reported)")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    args = parser.parse_args(argv)

    prompt_text = None
    if args.prompt_file:
        try:
            prompt_text = Path(args.prompt_file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"Cannot read prompt file: {exc}", file=sys.stderr)
            return 1
    try:
        models = args.models or _list_models(args.base_url)
    except (urllib.error.URLError, OSError) as exc:
        print(f"Ollama unreachable at {args.base_url}: {exc}", file=sys.stderr)
        return 1
    chat_models = [m for m in models if "embed" not in m.lower()]
    if not chat_models:
        print("No chat models found (only embedding models installed?).", file=sys.stderr)
        return 1

    thread_vals = args.threads or [None]
    batch_vals = args.batch or [None]
    repeats = max(1, int(args.repeat))
    print(
        f"{'model':<26} {'ctx':>6} {'threads':>7} {'batch':>6} {'prompt':>7} "
        f"{'prefill tok/s':>14} {'decode tok/s':>13} {'load s':>7} {'wall s':>8}"
    )
    for model in chat_models:
        for ctx in args.ctx:
            for threads, batch in itertools.product(thread_vals, batch_vals):
                try:
                    # Warm-up per combination: changing options reloads the
                    # runner/KV cache, and that one-off cost must not pollute
                    # the measured numbers.
                    _generate(
                        args.base_url,
                        model,
                        ctx,
                        2,
                        prompt_text="warmup",
                        threads=threads,
                        batch=batch,
                    )
                    prefill_vals: list[float] = []
                    decode_vals: list[float] = []
                    load_vals: list[float] = []
                    wall_vals: list[float] = []
                    prompt_count = 0
                    for _ in range(repeats):
                        r = _generate(
                            args.base_url,
                            model,
                            ctx,
                            args.tokens,
                            prompt_text=prompt_text,
                            threads=threads,
                            batch=batch,
                        )
                        prefill_vals.append(
                            _tok_per_s(r.get("prompt_eval_count"), r.get("prompt_eval_duration"))
                        )
                        decode_vals.append(_tok_per_s(r.get("eval_count"), r.get("eval_duration")))
                        load_vals.append(float(r.get("load_duration") or 0) / 1e9)
                        wall_vals.append(float(r.get("_wall_s", 0.0)))
                        prompt_count = int(r.get("prompt_eval_count") or prompt_count)
                except Exception as exc:
                    print(
                        f"{model:<26} ctx={ctx} threads={threads} batch={batch} failed: {exc}",
                        file=sys.stderr,
                    )
                    continue
                th = "-" if threads is None else str(threads)
                bt = "-" if batch is None else str(batch)
                print(
                    f"{model:<26} {ctx:>6} {th:>7} {bt:>6} {prompt_count:>7} "
                    f"{statistics.median(prefill_vals):>14.1f} "
                    f"{statistics.median(decode_vals):>13.1f} "
                    f"{statistics.median(load_vals):>7.1f} "
                    f"{statistics.median(wall_vals):>8.1f}",
                    flush=True,
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
