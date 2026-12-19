"""Phase 5 core logic: FIM prompt shaping, cleanup, debounce controller, poster."""
from __future__ import annotations

import json

from aura.core.inline_completion import (
    InlineCompletionController,
    build_fim_prompt,
    clean_completion,
    make_ollama_fim_poster,
)


def test_build_fim_prompt_markers_and_truncation():
    prompt = build_fim_prompt("abc", "xyz")
    assert prompt == "<|fim_prefix|>abc<|fim_suffix|>xyz<|fim_middle|>"
    long_prompt = build_fim_prompt("p" * 5000, "s" * 3000)
    head = long_prompt.split("<|fim_prefix|>")[1].split("<|fim_suffix|>")[0]
    tail = long_prompt.split("<|fim_suffix|>")[1].split("<|fim_middle|>")[0]
    assert len(head) == 4000 and set(head) == {"p"}
    assert len(tail) == 1500 and set(tail) == {"s"}


def test_clean_completion_cases():
    assert clean_completion("") == ""
    assert clean_completion("a + b\n\ndef sub():") == "a + b"
    assert clean_completion("\n    return message") == "    return message"
    assert clean_completion("```python\nx = 1\n```") == "x = 1"
    assert clean_completion("one<|fim_suffix|>two") == "one"
    assert clean_completion("l1\nl2\nl3\nl4") == "l1\nl2\nl3"
    assert clean_completion("\n\n\n") == ""


class _FakePoster:
    def __init__(self, result: str = "a + b", explode: bool = False) -> None:
        self.result = result
        self.explode = explode
        self.calls: list[tuple[str, str]] = []

    def __call__(self, prompt: str, model: str) -> str:
        self.calls.append((prompt, model))
        if self.explode:
            raise RuntimeError("ollama down")
        return self.result


def test_controller_debounce_and_stale_results():
    poster = _FakePoster()
    controller = InlineCompletionController(poster, model="m1", debounce_s=0.4)
    assert controller.schedule("   ", "x", now=10.0) is None  # empty prefix: no request

    first = controller.schedule("return ", "", now=10.0)
    assert first is not None
    assert controller.poll(now=10.2) is None  # still debouncing
    request = controller.poll(now=10.5)
    assert request is not None and request.request_id == first and request.model == "m1"

    # Typing again invalidates the in-flight generation.
    second = controller.schedule("return a", "", now=11.0)
    assert second is not None and second != first
    assert controller.accept_result(first, "a + b") is None
    assert controller.accept_result(second, "a + b\n\nignored") == "a + b"

    controller.invalidate()
    assert controller.accept_result(second, "a + b") is None


def test_controller_fetch_swallows_poster_errors():
    controller = InlineCompletionController(_FakePoster(explode=True))
    request_id = controller.schedule("x = ", "", now=0.0)
    assert request_id is not None
    request = controller.poll(now=1.0)
    assert request is not None
    assert controller.fetch(request) == ""


def test_poster_payload_and_response_parsing():
    captured: dict = {}

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self) -> bytes:
            return json.dumps({"response": "a + b"}).encode()

    def fake_opener(req, timeout=None):
        captured["url"] = req.full_url
        captured["payload"] = json.loads(req.data.decode())
        captured["timeout"] = timeout
        return _Response()

    poster = make_ollama_fim_poster("http://127.0.0.1:11434/", opener=fake_opener)
    assert poster("<|fim_prefix|>x", "qwen2.5-coder:1.5b") == "a + b"
    assert captured["url"] == "http://127.0.0.1:11434/api/generate"
    payload = captured["payload"]
    assert payload["raw"] is True
    assert payload["model"] == "qwen2.5-coder:1.5b"
    assert payload["options"]["num_ctx"] == 4096
