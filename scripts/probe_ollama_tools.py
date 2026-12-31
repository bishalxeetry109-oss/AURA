"""Probe direct Ollama structured tool calling with a safe read-only tool."""
from __future__ import annotations

import argparse
import json
import time
import urllib.request

TOOL = {
    "type": "function",
    "function": {
        "name": "read_known_file",
        "description": "Read a known file from the test workspace. Read-only; never modifies files.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative file path to read."}
            },
            "required": ["path"],
        },
    },
}


def post(url: str, payload: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return {"elapsed": round(time.perf_counter() - started, 3), "response": data}


def summarize(name: str, result: dict) -> dict:
    response = result.get("response", {})
    if name == "native":
        msg = response.get("message", {}) if isinstance(response, dict) else {}
        return {
            "model": response.get("model"),
            "elapsed": result["elapsed"],
            "content": msg.get("content", ""),
            "tool_calls": msg.get("tool_calls") or [],
            "has_structured_tool_call": bool(msg.get("tool_calls")),
            "done_reason": response.get("done_reason"),
        }
    choices = response.get("choices") or []
    msg = choices[0].get("message", {}) if choices else {}
    return {
        "model": response.get("model"),
        "elapsed": result["elapsed"],
        "content": msg.get("content", ""),
        "tool_calls": msg.get("tool_calls") or [],
        "has_structured_tool_call": bool(msg.get("tool_calls")),
        "finish_reason": choices[0].get("finish_reason") if choices else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", required=True)
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args()
    base = args.url.rstrip("/")
    prompt = (
        "Use the read_known_file tool to read README.md in the workspace. "
        "Do not answer from memory and do not print raw JSON."
    )
    common = {
        "model": args.model,
        "messages": [
            {"role": "system", "content": "You are a coding assistant. Call tools when requested."},
            {"role": "user", "content": prompt},
        ],
        "tools": [TOOL],
        "stream": False,
        "options": {"temperature": 0},
    }
    native = post(f"{base}/api/chat", common, args.timeout)
    openai_payload = dict(common)
    openai_payload["max_tokens"] = 2048
    openai = post(f"{base}/v1/chat/completions", openai_payload, args.timeout)
    print(
        json.dumps(
            {
                "tool_schema_chars": len(json.dumps(TOOL)),
                "native": summarize("native", native),
                "chat_completions": summarize("openai", openai),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
