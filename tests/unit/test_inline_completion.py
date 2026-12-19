"""Unit tests for inline completion (FIM prompting, cleanup, controller)."""
from __future__ import annotations

from pathlib import Path

import pytest

from aura.core.inline_completion import (
    InlineCompletionController,
    build_fim_prompt,
    clean_completion,
    make_ollama_fim_poster,
)


def test_build_fim_prompt_trims_prefix_and_suffix() -> None:
    prefix = "x" * 5000
    suffix = "y" * 2000
    prompt = build_fim_prompt(prefix, suffix)
    assert prompt.startswith("<|fim_prefix|>")
    assert "<|fim_suffix|>" in prompt
    assert prompt.endswith("<|fim_middle|>")
    # Prefix should be capped at _MAX_PREFIX_CHARS (4000)
    prefix_body = prompt.split("<|fim_prefix|>", 1)[1].split("<|fim_suffix|>", 1)[0]
    assert len(prefix_body) == 4000


def test_build_fim_prompt_short_passthrough() -> None:
    prompt = build_fim_prompt("def ", "\nreturn 1")
    assert "<|fim_prefix|>def " in prompt
    assert "<|fim_suffix|>\nreturn 1<|fim_middle|>" in prompt


def test_clean_completion_strips_fim_markers() -> None:
    # Model output only carries the middle marker (prefix/suffix stripped by server).
    raw = "def foo():\n    return 1<|endoftext|>"
    cleaned = clean_completion(raw)
    assert "def foo():" in cleaned
    assert "|endoftext" not in cleaned


def test_clean_completion_leading_blanks_dropped() -> None:
    cleaned = clean_completion("\n\n\ndef bar():\n    pass")
    assert cleaned.startswith("def bar():")


def test_clean_completion_blank_line_ends_suggestion() -> None:
    cleaned = clean_completion("def baz():\n    return 2\n\nlater stuff")
    assert cleaned == "def baz():\n    return 2"


def test_clean_completion_max_lines() -> None:
    cleaned = clean_completion("a\nb\nc\nd\ne")
    assert cleaned.count("\n") <= 2  # at most 3 lines


def test_controller_schedule_poll_invalidate() -> None:
    def poster(p: str, m: str) -> str:
        return "response"

    controller = InlineCompletionController(poster, debounce_s=0.4)
    now = 1000.0
    rid = controller.schedule("prefix", "suffix", now)
    assert rid == 1
    assert controller.poll(now) is None  # not due yet
    assert controller.poll(now + 0.5) is not None
    assert controller.poll(now + 0.5) is None  # consumed

    controller.schedule("p2", "s2", now + 1.0)
    controller.invalidate()
    assert controller.poll(now + 2.0) is None


def test_controller_accept_result_stale() -> None:
    def poster(p: str, m: str) -> str:
        return "hello world"

    controller = InlineCompletionController(poster)
    now = 0.0
    controller.schedule("p", "s", now)
    request = controller.poll(now + 1.0)
    assert request is not None
    # Different generation -> stale
    assert controller.accept_result(request.request_id - 1, "x") is None
    result = controller.accept_result(request.request_id, "hello world")
    assert result == "hello world"


def test_make_ollama_fim_poster_builds_payload() -> None:
    captured = {}
    poster = make_ollama_fim_poster(
        opener=lambda req, timeout=None: _FakeResp(captured, req),
    )
    out = poster("<|fim_prefix|>x<|fim_suffix|>y<|fim_middle|>", "qwen2.5-coder:1.5b")
    assert out == "ok"
    body = captured["body"]
    assert body["model"] == "qwen2.5-coder:1.5b"
    assert body["raw"] is True
    assert body["stream"] is False
    assert body["options"]["temperature"] == 0.2
    assert body["options"]["num_ctx"] == 4096
    assert body["options"]["num_predict"] == 64


class _FakeResp:
    def __init__(self, captured: dict, req) -> None:
        self.captured = captured
        self.req = req

    def __enter__(self):
        import json

        body = json.loads(self.req.data.decode("utf-8"))
        self.captured["body"] = body
        self.captured["url"] = self.req.full_url
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b'{"response":"ok"}'


@pytest.fixture()
def completion_controller(tmp_path: Path) -> InlineCompletionController:
    return InlineCompletionController(lambda p, m: "", debounce_s=0.1)

