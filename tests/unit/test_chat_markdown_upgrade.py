"""Rich markdown rendering enhancements for assistant chat messages."""
from __future__ import annotations

from aura.ui.widgets.chat_markdown import prose_to_html


def test_table_renders_header_and_rows() -> None:
    md = "| Plan | Cost |\n| --- | ---: |\n| Basic | 5 |\n| Pro | 12 |"
    html = prose_to_html(md, {"text": "#ffffff", "text_muted": "#999999", "accent_soft": "#6c94f5"})
    assert "<table" in html
    assert "Plan" in html and "Pro" in html and "12" in html
    assert html.count("<tr>") == 3


def test_blockquote_task_list_and_rule() -> None:
    md = "> quoted line\n> second line\n\n- [x] done item\n- [ ] open item\n\n---\n\nAfter rule"
    html = prose_to_html(md)
    assert "quoted line" in html and "second line" in html
    assert "border-left" in html
    assert "☑" in html and "☐" in html
    assert "<hr" in html
    assert "After rule" in html


def test_inline_strike_and_link_render() -> None:
    html = prose_to_html("~~old~~ and [docs](https://example.com/a?b=1)")
    assert "<s>old</s>" in html
    assert "<a href=" in html
    assert "https://example.com/a?b=1" in html
    assert ">docs</a>" in html


def test_plain_markdown_untouched() -> None:
    html = prose_to_html("**bold** and `code`")
    assert "<b>bold</b>" in html
    assert "<code" in html
