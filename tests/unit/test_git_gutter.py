from aura.core.git_gutter import markers_for_text


def test_markers_for_text_modified_added_deleted() -> None:
    original = "one\ntwo\nthree\n"
    assert markers_for_text(original, "one\nTWO\nthree\n") == {2: "modified"}
    assert markers_for_text(original, "one\ntwo\nthree\nfour\n") == {4: "added"}
    assert markers_for_text(original, "one\nthree\n") == {2: "deleted"}
    assert markers_for_text(original, "one\ntwo\nthree\n") == {}
    assert markers_for_text("", "a\nb\n") == {1: "added", 2: "added"}
