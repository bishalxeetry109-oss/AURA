"""Measure direct Ollama latency for a minimal prompt (Stage 05.3 validation)."""
from __future__ import annotations

import argparse
import json
import time
import urllib.request


def measure(url: str, model: str, prompt: str, timeout: float, num_ctx: int | None) -> dict:
    payload: dict = {
        "model": model,
        "prompt": prompt,
        "stream": True,
        "options": {"temperature": 0, "num_predict": 64},
    }
    if num_ctx:
        payload["options"]["num_ctx"] = num_ctx
    request = urllib.request.Request(
        f"{url.rstrip('/')}/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    first_token = 0.0
    chunks = 0
    text = ""
    result: dict = {}
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            for line in response:
                if not line.strip():
                    continue
                item = json.loads(line)
                if item.get("response"):
                    if not first_token:
                        first_token = time.perf_counter() - started
                    chunks += 1
                    text += str(item["response"])
                if item.get("done"):
                    result = item
                    break
    except Exception as exc:
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "total_seconds": round(time.perf_counter() - started, 3),
        }
    total = time.perf_counter() - started
    eval_count = result.get("eval_count") or 0
    eval_duration = result.get("eval_duration") or 0
    load_duration = result.get("load_duration") or 0
    prompt_eval_duration = result.get("prompt_eval_duration") or 0
    return {
        "ok": bool(result.get("done_reason")),
        "model": model,
        "done_reason": result.get("done_reason"),
        "startup_seconds": round(load_duration / 1e9, 3),
        "prompt_eval_seconds": round(prompt_eval_duration / 1e9, 3),
        "first_token_seconds": round(first_token, 3),
        "total_seconds": round(total, 3),
        "chunks": chunks,
        "eval_count": eval_count,
        "tokens_per_second": round(eval_count / (eval_duration / 1e9), 2) if eval_duration else None,
        "text": text.strip(),
        "request_options": payload["options"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", required=True)
    parser.add_argument("--prompt", default="Reply with exactly: OK")
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--num-ctx", type=int, default=0)
    args = parser.parse_args()
    print(
        json.dumps(
            measure(
                args.url,
                args.model,
                args.prompt,
                args.timeout,
                args.num_ctx or None,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
