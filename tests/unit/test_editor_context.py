"""Pure editor-context and diff-review tests for Stage 04."""
from __future__ import annotations

from typing import Any

from aura.core.diff_review import DiffReviewSession
from aura.core.editor_ai_api import apply_edits_to_text
from aura.core.editor_context import (
    CHAT_ACTIONS,
    build_chat_context,
    build_inline_edit_prompt,
    build_workspace_edit_prompt,
    collect_editor_context,
    edit_for_scope,
    find_function_span,
    parse_code_response,
    scope_text,
)


class _FakeEditor:
    def __init__(self, path: str, text: str, *, start=(1, 1), end=(1, 1), diagnostics=None) -> None:
        self.path = path
        self._text = text
        self._start = start
        self._end = end
        self._diagnostics = diagnostics or []

    def text(self) -> str:
        return self._text

    def get_current_file(self) -> str:
        return self.path

    def get_cursor_position(self) -> dict[str, int]:
        return {"line": self._end[0], "column": self._end[1]}

    def get_selection(self) -> dict[str, Any]:
        lines = self._text.splitlines()
        start_line, end_line = self._start[0], self._end[0]
        selected = "\n".join(lines[start_line - 1 : end_line]) if lines else ""
        return {
            "startLine": start_line,
            "startColumn": self._start[1],
            "endLine": end_line,
            "endColumn": self._end[1],
            "text": selected if (start_line, self._start[1]) != (end_line, self._end[1]) else "",
        }

    def get_surrounding_context(self, before: int = 10, after: int = 10) -> dict[str, Any]:
        from aura.core.editor_ai_api import surrounding_context

        return surrounding_context(self._text, self._end[0], self._end[1], before=before, after=after)

    def is_dirty(self) -> bool:
        return True

    def lsp_diagnostics(self) -> list[dict[str, Any]]:
        return self._diagnostics


def test_collect_editor_context_uses_editor_api() -> None:
    editor = _FakeEditor(
        "C:/proj/app.py",
        "def add(a, b):\n    return a + b\n",
        start=(2, 5),
        end=(2, 13),
        diagnostics=[{"message": "unused", "range": {"start": {"line": 1}}}],
    )
    context = collect_editor_context(editor, workspace_root="C:/proj")
    assert context.path == "C:/proj/app.py"
    assert context.language == "python"
    assert context.cursor == {"line": 2, "column": 13}
    assert context.selection["text"] == "    return a + b"
    assert context.dirty is True
    assert context.diagnostics and "unused" in build_chat_context(context)
    assert "C:/proj/app.py" in context.to_dict()["path"]


def test_scope_text_selection_function_and_file() -> None:
    text = "x = 1\n\ndef greet(name):\n    return 'hi ' + name\n\ny = 2\n"
    selected = _FakeEditor("a.py", text, start=(4, 1), end=(4, 25))
    context = collect_editor_context(selected)
    scope = scope_text(context, "selection")
    assert scope.name == "selection"
    assert "return 'hi '" in scope.original
    assert scope.start_line == 4

    no_selection = _FakeEditor("a.py", text, start=(4, 5), end=(4, 5))
    context = collect_editor_context(no_selection)
    function = scope_text(context, "function")
    assert function.name == "function"
    assert function.start_line == 3 and function.end_line == 4
    assert "def greet" in function.original
    file_scope = scope_text(context, "file")
    assert file_scope.original == text


def test_find_function_span_python_and_javascript() -> None:
    python_text = "def a():\n    return 1\n\ndef b():\n    value = 2\n    return value\n"
    span = find_function_span(python_text, 6)
    assert (span.start_line, span.end_line, span.name) == (4, 6, "b")
    js_text = "function outer() {\n  if (x) {\n    return 1;\n  }\n}\n"
    span = find_function_span(js_text, 3)
    assert (span.start_line, span.end_line) == (1, 5)


def test_edit_for_scope_and_apply_edits() -> None:
    text = "one\ntwo\nthree\n"
    editor = _FakeEditor("a.txt", text, start=(2, 1), end=(2, 4))
    context = collect_editor_context(editor)
    scope = scope_text(context, "selection")
    edit = edit_for_scope(context, scope, "TWO")
    assert apply_edits_to_text(text, [edit]) == "one\nTWO\nthree\n"


def test_prompt_builders_and_code_response_parsing() -> None:
    editor = _FakeEditor("src/app.ts", "const x = 1;\n")
    context = collect_editor_context(editor)
    scope = scope_text(context, "file")
    prompt = build_inline_edit_prompt("rename x to total", context, scope, language="typescript")
    assert "rename x to total" in prompt
    assert "Return ONLY" in prompt
    assert "src" not in prompt or "app.ts" in prompt
    workspace_prompt = build_workspace_edit_prompt("add feature", context, extra_context="tests")
    assert "Work directly in the open workspace" in workspace_prompt
    assert "add feature" in workspace_prompt

    assert parse_code_response("```python\nprint('hi')\n```") == "print('hi')"
    assert parse_code_response("before\n```js\nconst a = 1;\n```\nafter") == "const a = 1;"
    assert parse_code_response("plain replacement") == "plain replacement"
    assert parse_code_response("") == ""
    assert "explain_selection" in CHAT_ACTIONS


def test_diff_review_hunk_accept_reject_and_restore() -> None:
    original = "a\nb\nc\nd\ne\nf\ng\nh\ni\nj\nk\nl\n"
    proposed = "a\nB\nc\nd\ne\nf\ng\nh\ni\nJ\nk\nl\n"
    session = DiffReviewSession(original=original, proposed=proposed, path="x.txt")
    assert len(session.reviewable_hunks) == 2
    assert session.summary().added == 2 and session.summary().removed == 2
    assert session.is_accepted_all()
    assert session.result_text() == proposed

    first = session.reviewable_hunks[0][0]
    second = session.reviewable_hunks[1][0]
    session.reject_hunk(second)
    partial = session.result_text()
    assert "B" in partial and "J" not in partial
    session.accept_hunk(second)
    session.reject_hunk(first)
    assert "b" in session.result_text() and "B" not in session.result_text()
    session.accept_all()
    assert session.result_text() == proposed
    session.reject_all()
    assert session.result_text() == original
    assert session.restore_original() == original
    assert session.result_text() == original


def test_build_compact_chat_context_includes_dirty_buffer_selection_and_diagnostics() -> None:
    from aura.core.editor_context import build_compact_chat_context

    diagnostics = [{"message": "undefined name", "range": {"start": {"line": 1}}}]
    editor = _FakeEditor(
        "app.py",
        "def run():\n    return 1\n",
        start=(1, 1),
        end=(2, 5),
        diagnostics=diagnostics,
    )
    context = collect_editor_context(editor, workspace_root="/tmp/project")
    text = build_compact_chat_context(context)
    assert "File: app.py (python)" in text
    assert "unsaved changes" in text
    assert "Cursor: line 2, column 5" in text
    assert "Selected text" in text
    assert "Unsaved editor buffer" in text
    assert "def run():" in text
    assert "Diagnostics:" in text
    assert "undefined name" in text


def test_build_compact_chat_context_truncates_large_buffers_and_skips_empty() -> None:
    from aura.core.editor_context import EditorContext, build_compact_chat_context

    empty = EditorContext(
        path="",
        language="text",
        text="",
        cursor={"line": 1, "column": 1},
        selection={},
        surrounding={},
        viewport={},
    )
    assert build_compact_chat_context(empty) == ""
    big = EditorContext(
        path="big.py",
        language="python",
        text="x" * 5000,
        cursor={"line": 1, "column": 1},
        selection={},
        surrounding={},
        viewport={},
        dirty=False,
    )
    text = build_compact_chat_context(big, max_chars=1000)
    assert "Current file contents" in text
    assert "truncated" in text
    assert len(text) < 2500
