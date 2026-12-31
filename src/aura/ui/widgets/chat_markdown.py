"""Pure-Python Markdown segmentation and safe Qt RichText conversion for ChatPanel."""
from __future__ import annotations

import html as html_lib
import re

_FENCE_RE = re.compile(r"```([^\n`]*)\n(.*?)(?:\n```|$)", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^\*\n]+?)\*(?!\*)")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$")
_BULLET_RE = re.compile(r"^[-*]\s+(.+)$")
_NUMBERED_RE = re.compile(r"^(\d+)\.\s+(.+)$")
_TASK_RE = re.compile(r"^[-*]\s+\[( |x|X)\]\s+(.+)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_HR_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_STRIKE_RE = re.compile(r"~~(.+?)~~")
_LINK_RE = re.compile(r"\[([^\]\n]+)\]\(([^)\s]+)\)")


def _split_table_row(line: str) -> list[str]:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [cell.strip() for cell in text.split("|")]


def split_markdown_segments(text: str) -> list[tuple[str, str, str]]:
    """Split markdown text into [('prose'|'code', lang, content), ...].

    Supports incomplete trailing fences during live token streaming.
    """
    if not text:
        return []
    segments: list[tuple[str, str, str]] = []
    pos = 0
    for match in _FENCE_RE.finditer(text):
        start, end = match.span()
        if start > pos:
            prose = text[pos:start].strip("\n")
            if prose:
                segments.append(("prose", "", prose))
        lang = match.group(1).strip()
        code = match.group(2)
        if code.endswith("\n```"):
            code = code[:-4]
        segments.append(("code", lang or "code", code))
        pos = end
    if pos < len(text):
        tail = text[pos:].strip("\n")
        if tail:
            segments.append(("prose", "", tail))
    return segments


def _format_inline(escaped_line: str, code_bg: str, code_fg: str) -> str:
    placeholders: list[str] = []

    def _save_code(match: re.Match[str]) -> str:
        idx = len(placeholders)
        inner = match.group(1)
        placeholders.append(
            f"<code style='background:{code_bg};color:{code_fg};"
            f"padding:1px 4px;border-radius:4px;font-family:monospace'>{inner}</code>"
        )
        return f"\x00CODE{idx}\x00"

    def _save_link(match: re.Match[str]) -> str:
        idx = len(placeholders)
        label = match.group(1)
        raw_url = html_lib.unescape(match.group(2))
        safe_url = html_lib.escape(raw_url, quote=True)
        placeholders.append(
            f"<a href=\"{safe_url}\" style='color:{code_fg}'>{label}</a>"
        )
        return f"\x00CODE{idx}\x00"

    text = _INLINE_CODE_RE.sub(_save_code, escaped_line)
    text = _LINK_RE.sub(_save_link, text)
    text = _STRIKE_RE.sub(r"<s>\1</s>", text)
    text = _BOLD_RE.sub(r"<b>\1</b>", text)
    text = _ITALIC_RE.sub(r"<i>\1</i>", text)
    for idx, snippet in enumerate(placeholders):
        text = text.replace(f"\x00CODE{idx}\x00", snippet)
    return text


def prose_to_html(md: str, tokens: dict[str, str] | None = None) -> str:
    """Convert escaped markdown prose into clean RichText HTML for QLabel."""
    if not md:
        return ""
    tok = tokens or {}
    code_bg = tok.get("surface_alt", "#262B37")
    code_fg = tok.get("accent_soft", "#7D94FF")
    muted = tok.get("text_muted", "#9AA3B4")
    heading_color = tok.get("text", "#E9EBF1")

    def _render_table(header: list[str], rows: list[list[str]]) -> str:
        parts = ["<table cellspacing='0' cellpadding='5' width='100%'>"]
        if header:
            cells = "".join(
                f"<td style='border-bottom:1px solid {heading_color};font-weight:600;color:{heading_color}'>"
                f"{_format_inline(html_lib.escape(cell), code_bg, code_fg)}</td>"
                for cell in header
            )
            parts.append(f"<tr>{cells}</tr>")
        for row in rows:
            cells = "".join(
                f"<td style='border-bottom:1px solid {muted}'>"
                f"{_format_inline(html_lib.escape(cell), code_bg, code_fg)}</td>"
                for cell in row
            )
            parts.append(f"<tr>{cells}</tr>")
        parts.append("</table>")
        return "".join(parts)

    out_lines: list[str] = []
    lines = md.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx].rstrip()
        if not line.strip():
            out_lines.append("<div style='height:8px'></div>")
            idx += 1
            continue

        # Pipe table: header row followed by a delimiter row.
        stripped = line.strip()
        if (
            "|" in stripped
            and idx + 1 < len(lines)
            and _TABLE_SEP_RE.match(lines[idx + 1])
        ):
            header = _split_table_row(stripped)
            body_rows: list[list[str]] = []
            idx += 2
            while idx < len(lines) and lines[idx].strip() and "|" in lines[idx]:
                cells = _split_table_row(lines[idx])
                if len(cells) < len(header):
                    cells = cells + [""] * (len(header) - len(cells))
                body_rows.append(cells[: len(header)])
                idx += 1
            out_lines.append(_render_table(header, body_rows))
            continue

        if _HR_RE.match(line):
            out_lines.append(
                f"<hr style='border:none;border-top:1px solid {muted}'>"
            )
            idx += 1
            continue

        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while idx < len(lines) and lines[idx].strip().startswith(">"):
                quote_lines.append(lines[idx].strip()[1:].strip())
                idx += 1
            body = "<br>".join(
                _format_inline(html_lib.escape(q), code_bg, code_fg) for q in quote_lines
            )
            out_lines.append(
                f"<div style='border-left:3px solid {code_fg};margin:4px 0;padding-left:8px;color:{muted}'>"
                f"{body}</div>"
            )
            continue

        h_match = _HEADING_RE.match(line.strip())
        if h_match:
            level = len(h_match.group(1))
            title = _format_inline(html_lib.escape(h_match.group(2).strip()), code_bg, code_fg)
            size = {1: "15px", 2: "14px", 3: "13px", 4: "13px"}.get(level, "13px")
            out_lines.append(
                f"<div style='font-weight:700;font-size:{size};color:{heading_color};"
                f"margin:6px 0 2px 0'>{title}</div>"
            )
            idx += 1
            continue

        t_match = _TASK_RE.match(line.lstrip())
        if t_match:
            indent = len(line) - len(line.lstrip())
            pad = min(32, 8 + indent * 4)
            mark = "☑" if t_match.group(1).lower() == "x" else "☐"
            body = _format_inline(html_lib.escape(t_match.group(2)), code_bg, code_fg)
            out_lines.append(
                f"<div style='margin:1px 0 1px {pad}px'><span style='color:{muted}'>{mark}</span> {body}</div>"
            )
            idx += 1
            continue

        b_match = _BULLET_RE.match(line.lstrip())
        if b_match:
            indent = len(line) - len(line.lstrip())
            pad = min(32, 8 + indent * 4)
            body = _format_inline(html_lib.escape(b_match.group(1)), code_bg, code_fg)
            out_lines.append(
                f"<div style='margin:1px 0 1px {pad}px'><span style='color:{muted}'>•</span> {body}</div>"
            )
            idx += 1
            continue

        n_match = _NUMBERED_RE.match(line.lstrip())
        if n_match:
            indent = len(line) - len(line.lstrip())
            pad = min(32, 8 + indent * 4)
            num = n_match.group(1)
            body = _format_inline(html_lib.escape(n_match.group(2)), code_bg, code_fg)
            out_lines.append(
                f"<div style='margin:1px 0 1px {pad}px'><span style='color:{muted}'>{num}.</span> {body}</div>"
            )
            idx += 1
            continue

        body = _format_inline(html_lib.escape(line), code_bg, code_fg)
        out_lines.append(f"<div>{body}</div>")
        idx += 1

    return "<div style='line-height:160%'>" + "".join(out_lines) + "</div>"
