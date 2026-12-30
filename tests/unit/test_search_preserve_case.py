import pytest

from aura.ui.widgets.search_panel import apply_preserve_case


@pytest.mark.parametrize(
    ("original", "replacement", "expected"),
    [
        ("FOO", "bar", "BAR"),
        ("foo", "BAR", "bar"),
        ("Foo", "bar", "Bar"),
        ("FooBar", "baz", "baz"),
        ("foo_bar", "baz", "baz"),
        ("123", "baz", "baz"),
    ],
)
def test_apply_preserve_case(original, replacement, expected):
    assert apply_preserve_case(original, replacement) == expected
