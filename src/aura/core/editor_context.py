"""Editor context collection and prompt construction for ACP inline editing."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aura.core.editor_ai_api import surrounding_context

INLINE_SCOPES = ("selection", "function", "file", "multi_file")


@dataclass(frozen=True)
class FunctionSpan:
    start_line: int
    end_line: int
    name: str = ""


@dataclass
class EditorContext:
    path: str
    language: str
    text: str
    cursor: dict[str, int]
    selection: dict[str, Any]
    surrounding: dict[str, Any]
    viewport: dict[str, Any]
    workspace_root: str = ""
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    dirty: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "language": self.language,
            "text": self.text,
            "cursor": dict(self.cursor),
            "selection": dict(self.selection),
            "surrounding": dict(self.surrounding),
            "viewport": dict(self.viewport),
            "workspace_root": self.workspace_root,
            "diagnostics": [dict(item) for item in self.diagnostics],
            "dirty": self.dirty,
        }


def language_for_path(path: str) -> str:
    suffix = Path(path).suffix.lower()
    return {
        ".py": "python",
        ".pyw": "python",
        ".js": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".json": "json",
        ".md": "markdown",
        ".css": "css",
        ".html": "html",
        ".cpp": "cpp",
        ".cc": "cpp",
        ".c": "c",
        ".h": "c",
        ".hpp": "cpp",
        ".rs": "rust",
        ".go": "go",
        ".java": "java",
        ".rb": "ruby",
        ".sh": "shell",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".toml": "toml",
    }.get(suffix, "text")


def collect_editor_context(
    editor: Any,
    *,
    workspace_root: str = "",
    viewport_before: int = 80,
    viewport_after: int = 80,
) -> EditorContext:
    """Read real state through the shared editor AI API."""
    path = str(editor.get_current_file() or "")
    text = str(editor.text() or "")
    cursor = editor.get_cursor_position()
    selection = editor.get_selection()
    line = int(cursor.get("line", 1) or 1)
    column = int(cursor.get("column", 1) or 1)
    surrounding = editor.get_surrounding_context(12, 12)
    lines = text.splitlines()
    start = max(1, line - max(0, viewport_before))
    end = min(len(lines), line + max(0, viewport_after))
    viewport = {
        "text": "\n".join(lines[start - 1 : end]) if lines else "",
        "startLine": start,
        "endLine": end,
    }
    diagnostics_fn = getattr(editor, "lsp_diagnostics", None)
    diagnostics: list[dict[str, Any]] = []
    if callable(diagnostics_fn):
        try:
            raw = diagnostics_fn()
            if isinstance(raw, list):
                diagnostics = [dict(item) for item in raw if isinstance(item, dict)]
        except Exception:
            diagnostics = []
    surrounding = dict(surrounding)
    surrounding.setdefault("line", line)
    surrounding.setdefault("column", column)
    return EditorContext(
        path=path,
        language=language_for_path(path),
        text=text,
        cursor={"line": line, "column": column},
        selection={
            "startLine": int(selection.get("startLine", line) or line),
            "startColumn": int(selection.get("startColumn", column) or column),
            "endLine": int(selection.get("endLine", line) or line),
            "endColumn": int(selection.get("endColumn", column) or column),
            "text": str(selection.get("text", "") or ""),
        },
        surrounding=surrounding,
        viewport=viewport,
        workspace_root=str(workspace_root or ""),
        diagnostics=diagnostics,
        dirty=bool(getattr(editor, "is_dirty", lambda: False)()),
    )


_PY_DEF_RE = re.compile(r"^(\s*)(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)")
_JS_DEF_RE = re.compile(
    r"^(\s*)(?:export\s+)?(?:default\s+)?(?:async\s+)?"
    r"(?:function\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function|\([^)]*\)\s*=>)|"
    r"([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{)"
)


def find_function_span(text: str, line: int) -> FunctionSpan:
    """Find the enclosing Python/brace function for a one-based line."""
    lines = text.splitlines()
    if not lines:
        return FunctionSpan(1, max(1, line))
    target = max(1, min(int(line or 1), len(lines)))
    best: FunctionSpan | None = None
    for index in range(target - 1, -1, -1):
        candidate = lines[index]
        py = _PY_DEF_RE.match(candidate)
        js = _JS_DEF_RE.match(candidate) if py is None else None
        if py is None and js is None:
            continue
        if js is not None:
            js_name = next((group for group in js.groups()[1:] if group), "")
            if js_name in {"if", "for", "while", "switch", "catch", "with", "function"}:
                continue
        indent = len(candidate) - len(candidate.lstrip())
        if indent > 0 and py is not None:
            continue
        name = ""
        if py is not None:
            name = py.group(2)
        else:
            name = next((group for group in js.groups()[1:] if group), "")
        if py is not None:
            end = len(lines)
            last_nonblank = index + 1
            for cursor_line in range(index + 1, len(lines)):
                raw = lines[cursor_line]
                if not raw.strip():
                    continue
                current_indent = len(raw) - len(raw.lstrip())
                if current_indent <= indent:
                    end = last_nonblank
                    break
                last_nonblank = cursor_line + 1
            else:
                end = last_nonblank
            best = FunctionSpan(index + 1, end, name)
            break
        start = index + 1
        depth = 0
        seen_open = False
        end = len(lines)
        for cursor_line in range(index, len(lines)):
            raw = lines[cursor_line]
            stripped = _strip_strings_and_comments(raw)
            for character in stripped:
                if character == "{":
                    depth += 1
                    seen_open = True
                elif character == "}":
                    depth -= 1
            if seen_open and depth <= 0:
                end = cursor_line + 1
                break
        best = FunctionSpan(start, max(start, end), name)
        break
    if best is None:
        return FunctionSpan(target, target)
    if not (best.start_line <= target <= best.end_line):
        return FunctionSpan(target, target)
    return best


def _strip_strings_and_comments(line: str) -> str:
    out: list[str] = []
    quote = ""
    escaped = False
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
            out.append(" ")
        else:
            if char in {"'", '"', "`"}:
                quote = char
                out.append(" ")
            elif char == "/" and index + 1 < len(line) and line[index + 1] == "/":
                break
            elif char == "#":
                break
            else:
                out.append(char)
            index += 1
            continue
        index += 1
    return "".join(out)


@dataclass(frozen=True)
class EditScope:
    name: str
    start_line: int
    end_line: int
    original: str
    label: str


def scope_text(context: EditorContext, scope: str) -> EditScope:
    """Resolve exactly what the user authorized the agent to edit."""
    name = scope if scope in INLINE_SCOPES else "selection"
    if name == "selection":
        selected = context.selection.get("text", "")
        if selected.strip():
            return EditScope(
                "selection",
                int(context.selection.get("startLine", 1)),
                int(context.selection.get("endLine", context.cursor.get("line", 1))),
                str(selected),
                "Selection",
            )
        span = find_function_span(context.text, context.cursor.get("line", 1))
        original = _slice_lines(context.text, span.start_line, span.end_line)
        return EditScope("selection", span.start_line, span.end_line, original, "Current function")
    if name == "function":
        span = find_function_span(context.text, context.cursor.get("line", 1))
        return EditScope(
            "function",
            span.start_line,
            span.end_line,
            _slice_lines(context.text, span.start_line, span.end_line),
            f"Function {span.name}".strip(),
        )
    if name == "multi_file":
        # Multi-file work is delegated to the full Kilo workspace agent; for
        # inline review we still target the current file's visible context.
        return EditScope("multi_file", 1, max(1, len(context.text.splitlines())), context.text, "Current file")
    return EditScope("file", 1, max(1, len(context.text.splitlines())), context.text, "Current file")


def _slice_lines(text: str, start_line: int, end_line: int) -> str:
    lines = text.splitlines()
    start = max(1, start_line)
    end = max(start, min(len(lines), end_line))
    return "\n".join(lines[start - 1 : end])


def line_offsets(text: str) -> list[int]:
    offsets = [0]
    for index, character in enumerate(text):
        if character == "\n":
            offsets.append(index + 1)
    return offsets


def range_for_original(text: str, original: str, *, search_from_line: int = 1) -> dict[str, int]:
    """Compute one-based start/end line/column for the authorized slice."""
    if not text:
        return {"startLine": 1, "startColumn": 1, "endLine": 1, "endColumn": 1}
    lines = text.splitlines()
    needle = original.splitlines()
    start_line = max(1, search_from_line)
    if needle:
        for index in range(start_line - 1, len(lines) - len(needle) + 1):
            if lines[index : index + len(needle)] == needle:
                return {
                    "startLine": index + 1,
                    "startColumn": 1,
                    "endLine": index + len(needle),
                    "endColumn": len(lines[index + len(needle) - 1]) + 1,
                }
    if len(needle) == 1 and needle[0] in lines:
        index = lines.index(needle[0])
        return {
            "startLine": index + 1,
            "startColumn": 1,
            "endLine": index + 1,
            "endColumn": len(lines[index]) + 1,
        }
    # Fall back to the authorized line span when whitespace differs.
    end_line = min(len(lines), max(1, start_line + max(1, len(needle)) - 1))
    return {
        "startLine": max(1, start_line),
        "startColumn": 1,
        "endLine": end_line,
        "endColumn": len(lines[end_line - 1]) + 1 if lines else 1,
    }


def edit_for_scope(
    context: EditorContext, scope: EditScope, replacement: str
) -> dict[str, Any]:
    rng = range_for_original(context.text, scope.original, search_from_line=scope.start_line)
    return {**rng, "text": replacement}


def build_inline_edit_prompt(
    instruction: str,
    context: EditorContext,
    scope: EditScope,
    *,
    extra_context: str = "",
    language: str = "",
) -> str:
    lang = language or context.language or "text"
    extra = f"\nAdditional context:\n{extra_context.strip()[:12000]}\n" if extra_context.strip() else ""
    return (
        "You are editing code inside an IDE through a read-only proposal channel.\n"
        "Return ONLY the complete replacement code for the target scope. "
        "Do not edit files, do not run tools, do not use markdown fences unless needed, "
        "and do not repeat the entire file unless the scope is the whole file.\n"
        "Preserve existing behavior outside the requested change and keep formatting consistent.\n\n"
        f"File: {Path(context.path).name if context.path else 'Untitled'} ({lang})\n"
        f"Target scope: {scope.label} (lines {scope.start_line}-{scope.end_line})\n"
        f"Cursor: line {context.cursor.get('line', 1)}, column {context.cursor.get('column', 1)}\n"
        f"Instruction: {instruction.strip()}\n{'=' * 60}\n"
        f"Target code:\n{scope.original}\n{'=' * 60}\n"
        f"Surrounding context:\n{context.surrounding.get('text', '')}\n"
        f"{extra}"
        "Replacement code:"
    )


def build_workspace_edit_prompt(
    instruction: str,
    context: EditorContext,
    *,
    extra_context: str = "",
) -> str:
    """Prompt sent to the full Kilo ACP workspace agent for multi-file edits."""
    lang = context.language or language_for_path(context.path)
    selection = context.selection.get("text", "")
    selection_note = (
        f"\nSelected code:\n{selection[:12000]}\n" if selection.strip() else ""
    )
    extra = (
        f"\nAdditional context:\n{extra_context.strip()[:12000]}\n"
        if extra_context.strip()
        else ""
    )
    return (
        "Work directly in the open workspace using your normal tools and permission flow. "
        "Make the smallest complete set of multi-file changes required by the instruction, "
        "preserve unrelated user edits, and report every changed file.\n\n"
        f"Active file: {context.path or 'none'} ({lang})\n"
        "Cursor: line "
        f"{context.cursor.get('line', 1)}, column {context.cursor.get('column', 1)}\n"
        f"Instruction: {instruction.strip()}\n\n"
        f"Current file context:\n{context.surrounding.get('text', '')}\n"
        f"{selection_note}{extra}"
    )


_FENCE_RE = re.compile(r"```[ \t]*([\w+-]*)[ \t]*\r?\n(.*?)```", re.DOTALL)


def parse_code_response(response: str) -> str:
    """Extract the replacement code from an agent response without inventing text."""
    raw = str(response or "")
    if not raw.strip():
        return ""
    blocks = _FENCE_RE.findall(raw)
    if blocks:
        fenced = [(language, body) for language, body in blocks if body.strip()]
        if fenced:
            best = max(fenced, key=lambda item: len(item[1].strip()))
            code = best[1]
            if code.endswith("\n") and not code.endswith("\n\n"):
                code = code.rstrip("\n")
            return code
    if raw.lstrip().startswith("```"):
        lines = raw.strip().splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines)
    lines = raw.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)

CHAT_ACTIONS: dict[str, tuple[str, str]] = {
    "explain_selection": (
        "Explain selected code",
        "Explain the selected code in detail. Cover its purpose, control flow, inputs, "
        "outputs, side effects, and any risky assumptions.",
    ),
    "refactor_selection": (
        "Refactor selection",
        "Refactor the selected code for clarity, safety, and maintainability without "
        "changing its public behavior. Show the proposed replacement.",
    ),
    "fix_error": (
        "Fix this error",
        "Diagnose the current error using the attached diagnostics and surrounding code, "
        "then propose a minimal fix.",
    ),
    "generate_tests": (
        "Generate unit tests",
        "Generate focused unit tests for the selected code or current file. Match the "
        "project's test framework and cover edge cases.",
    ),
    "optimize_function": (
        "Optimize function",
        "Optimize the selected function/current function for performance and allocation "
        "pressure while preserving behavior. Explain the tradeoffs.",
    ),
    "add_documentation": (
        "Add documentation",
        "Add clear documentation/docstrings for the selected code or current file "
        "without changing runtime behavior.",
    ),
    "review_current_file": (
        "Review current file",
        "Review the current file for correctness bugs, edge cases, security issues, and "
        "maintainability problems. Reference concrete lines.",
    ),
    "propose_fix": (
        "Propose a fix",
        "Investigate the selected code or current file and propose a correction with "
        "file and line references, rationale, and tests that would verify it. "
        "Do not modify files; provide the proposal for review only.",
    ),
    "apply_suggested_changes": (
        "Propose a fix",
        "Propose a correction for the active editor context without modifying files. "
        "Show the suggested code, rationale, and verification tests.",
    ),
}


CHAT_EDITOR_CONTEXT_MAX_CHARS = 12000


def build_compact_chat_context(
    context: EditorContext,
    *,
    max_chars: int = CHAT_EDITOR_CONTEXT_MAX_CHARS,
    include_diagnostics: bool = True,
) -> str:
    """Compact live-editor block attached to every chat prompt.

    Carries the active file's in-memory buffer (so unsaved edits are visible),
    cursor, selection and diagnostics. Bounded so the prompt budget stays sane.
    """
    if not context.path and not (context.text or "").strip():
        return ""
    limit = max(1000, int(max_chars or CHAT_EDITOR_CONTEXT_MAX_CHARS))
    header = [f"File: {context.path or 'Untitled'} ({context.language or 'text'})"]
    if context.dirty:
        header.append(
            "State: unsaved changes in the editor buffer (the file on disk may be stale)."
        )
    header.append(
        f"Cursor: line {context.cursor.get('line', 1)}, column {context.cursor.get('column', 1)}"
    )
    parts = ["\n".join(header)]
    selection = str(context.selection.get("text", "") or "")
    if selection.strip():
        parts.append(
            "Selected text (lines "
            f"{context.selection.get('startLine')}-{context.selection.get('endLine')}):\n"
            f"```\n{selection[: min(limit, 6000)]}\n```"
        )
    buffer_text = str(context.text or "")
    if buffer_text.strip():
        clipped = buffer_text
        note = ""
        if len(clipped) > limit:
            clipped = clipped[:limit]
            note = f"\n... [truncated: showing first {limit} of {len(buffer_text)} characters]"
        label = "Unsaved editor buffer" if context.dirty else "Current file contents"
        parts.append(f"{label}:\n```\n{clipped}{note}\n```")
    if include_diagnostics and context.diagnostics:
        diag_lines = []
        for item in context.diagnostics[:20]:
            line = item.get("range", {}).get("start", {}).get("line")
            if isinstance(line, int):
                line += 1
            diag_lines.append(f"- line {line or '?'}: {item.get('message', '')}")
        if diag_lines:
            parts.append("Diagnostics:\n" + "\n".join(diag_lines))
    return "\n\n".join(parts)


def build_chat_context(context: EditorContext, *, include_diagnostics: bool = True) -> str:
    parts = [
        f"File: {context.path or 'Untitled'} ({context.language})",
        f"Cursor: line {context.cursor.get('line', 1)}, column {context.cursor.get('column', 1)}",
    ]
    if context.dirty:
        parts.append("The editor has unsaved changes.")
    selection = context.selection.get("text", "")
    if selection.strip():
        parts.append(
            "Selection (lines "
            f"{context.selection.get('startLine')}-{context.selection.get('endLine')}):\n"
            f"{selection[:12000]}"
        )
    if context.surrounding.get("text"):
        parts.append(
            f"Surrounding code (lines {context.surrounding.get('startLine')}-{context.surrounding.get('endLine')}):\n"
            f"{context.surrounding.get('text')}"
        )
    if include_diagnostics and context.diagnostics:
        diag_lines = []
        for item in context.diagnostics[:20]:
            line = item.get("range", {}).get("start", {}).get("line")
            if isinstance(line, int):
                line += 1
            message = item.get("message", "")
            diag_lines.append(f"- line {line or '?'}: {message}")
        if diag_lines:
            parts.append("Diagnostics:\n" + "\n".join(diag_lines))
    return "\n\n".join(parts)


def context_summary(context: EditorContext) -> dict[str, Any]:
    return {
        "path": context.path,
        "language": context.language,
        "cursor": dict(context.cursor),
        "selection_lines": [
            context.selection.get("startLine"),
            context.selection.get("endLine"),
        ],
        "diagnostic_count": len(context.diagnostics),
        "dirty": context.dirty,
        "lines": len(context.text.splitlines()),
    }


def surrounding_from_context(text: str, line: int, column: int = 1) -> dict[str, Any]:
    return surrounding_context(text, line, column)
