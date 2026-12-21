import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    try:
        import PyQt6  # noqa: F401
    except Exception:
        pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.chat_panel import _CodeBlock, _MessageBubble


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_code_block_highlight_deferred_until_final(qapp):
    block = _CodeBlock("python", "x = 1\n")
    block.set_code("python", "x = 1\ny = 2\n")
    assert not getattr(block, "_highlighted", False)
    block.set_code("python", "x = 1\ny = 2\n", final=True)
    assert getattr(block, "_highlighted", False) is True
    block.close()


def test_message_bubble_final_render_highlights_code(qapp):
    bubble = _MessageBubble("Kilo", "", kind="assistant")
    markdown = "Before\n\n```python\nx = 1\n```\n\nafter\n"
    bubble.set_text(markdown)
    code_blocks = [w for _k, w in bubble._segment_widgets if isinstance(w, _CodeBlock)]
    assert code_blocks
    assert not getattr(code_blocks[0], "_highlighted", False)
    bubble.set_text(markdown, final=True)
    assert getattr(code_blocks[0], "_highlighted", False) is True
    bubble.close()


def test_compose_prompt_injects_semantic_and_repo_map(qapp, app_state, tmp_path):
    import time as _time

    from aura.core.embedding_cache import EmbeddingCache
    from aura.core.symbol_index import SymbolIndex
    from aura.ui.widgets.chat_panel import ChatPanel

    (tmp_path / "mod.py").write_text(
        "def parse_config(path):\n    with open(path) as f:\n        return f.read()\n",
        encoding="utf-8",
    )
    panel = ChatPanel(app_state)
    symbols = SymbolIndex(tmp_path / "symbols.db")
    symbols.index_project(tmp_path)
    panel._symbol_index = symbols
    panel._symbols_indexed_at = _time.monotonic()
    # Prime the embedding cache so its snippet is present and deterministic.
    cache = EmbeddingCache(tmp_path / "emb.db")
    cache.index_project(tmp_path)
    panel._embedding_cache = cache
    panel._embeddings_indexed_at = _time.monotonic()

    prompt = panel._compose_prompt_with_attachments("read a config file")
    assert prompt.startswith("[repo-map]")
    assert "[semantic-chunks]" in prompt
    assert prompt.index("[repo-map]") < prompt.index("[semantic-chunks]")
    assert prompt.rstrip().endswith("read a config file")
    panel.close()
    symbols.close()
    cache.close()


def test_compose_prompt_no_context_still_ends_with_user_text(qapp, app_state, tmp_path):
    from aura.ui.widgets.chat_panel import ChatPanel

    panel = ChatPanel(app_state)
    prompt = panel._compose_prompt_with_attachments("hello there")
    assert prompt.rstrip().endswith("hello there")
    panel.close()


def test_compose_prompt_injects_repo_map_first(qapp, app_state, tmp_path):
    import time as _time

    from aura.core.symbol_index import SymbolIndex
    from aura.ui.widgets.chat_panel import ChatPanel

    (tmp_path / "mod.py").write_text(
        "class Alpha:\n    def run(self):\n        pass\n", encoding="utf-8"
    )
    panel = ChatPanel(app_state)
    index = SymbolIndex(tmp_path / "symbols.db")
    index.index_project(tmp_path)
    panel._symbol_index = index
    panel._symbols_indexed_at = _time.monotonic()

    prompt = panel._compose_prompt_with_attachments("please fix Alpha run")
    # Static prefix: repo-map first (label-sorted), then semantic chunks,
    # then attachments, then the user message last (KV-cache friendly).
    assert prompt.startswith("[repo-map]")
    assert "mod.py:" in prompt
    assert prompt.rstrip().endswith("please fix Alpha run")
    # Semantic cache may or may not be ready in this test; if present it is
    # ordered after repo-map and still before the user text.
    if "[semantic-chunks]" in prompt:
        assert prompt.index("[repo-map]") < prompt.index("[semantic-chunks]")
    panel.close()
    index.close()


def test_streaming_indicator_shows_and_hides_on_finish(qapp, app_state):
    from aura.ui.widgets.chat_panel import ChatPanel

    panel = ChatPanel(app_state)
    panel._show_streaming_indicator()
    label = panel._streaming_label
    assert label is not None
    assert label.text() == "Kilo is working…"
    assert panel.chat_layout.indexOf(label) >= 0

    # Re-showing re-bottoms the indicator below newer content.
    bubble = panel._add_bubble("You", "hello", kind="user")
    panel._show_streaming_indicator()
    assert panel.chat_layout.indexOf(panel._streaming_label) > panel.chat_layout.indexOf(bubble)

    panel._finish_task("Completed")
    assert panel._streaming_label is None
    panel.close()
