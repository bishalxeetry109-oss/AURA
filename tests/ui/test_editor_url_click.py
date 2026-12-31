import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.code_editor import CodeEditorWidget


def test_url_at_detects_url_under_cursor():
    text = "see https://example.com/path?q=1 now"
    assert CodeEditorWidget.url_at(text, 10) == "https://example.com/path?q=1"
    assert CodeEditorWidget.url_at(text, 0) is None


def test_url_at_strips_trailing_punctuation():
    text = "(https://example.com)."
    assert CodeEditorWidget.url_at(text, 5) == "https://example.com"
