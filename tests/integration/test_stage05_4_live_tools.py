"""Opt-in live structured tool-call compatibility probe (Stage 05.4)."""
from __future__ import annotations

import json
import os
import urllib.request

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("KALI_STAGE05_LIVE") != "1",
    reason="Set KALI_STAGE05_LIVE=1 to run live local model probes",
)


def _post(url: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def test_direct_ollama_structured_tool_call_probe() -> None:
    tool = {
        "type": "function",
        "function": {
            "name": "read_known_file",
            "description": "Read a known file. Read-only.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    }
    model = os.environ.get("KALI_STAGE05_MODEL", "qwen2.5-coder:3b")
    base = os.environ.get("KALI_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    result = _post(
        f"{base}/api/chat",
        {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": (
                        "Use the read_known_file tool to read README.md. "
                        "Do not answer from memory."
                    ),
                }
            ],
            "tools": [tool],
            "stream": False,
            "options": {"temperature": 0},
        },
    )
    message = result.get("message") or {}
    assert isinstance(message, dict)
    assert "content" in message
